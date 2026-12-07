import json
import tempfile
import unittest
from pathlib import Path

from app import create_app


class MemoryCache:
    def __init__(self):
        self.values = {}

    def get(self, key):
        return self.values.get(key)

    def setex(self, key, _seconds, value):
        self.values[key] = value

    def delete(self, *keys):
        for key in keys:
            self.values.pop(key, None)


class ApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.cache = MemoryCache()
        self.app = create_app(
            {
                "TESTING": True,
                "DATABASE": str(Path(self.temp_dir.name) / "test.db"),
                "CACHE": self.cache,
            }
        )
        self.client = self.app.test_client()

    def tearDown(self):
        self.temp_dir.cleanup()

    def test_product_create_read_cache_and_update_invalidation(self):
        created = self.client.post(
            "/api/products",
            json={"name": "Caderno", "price": 12.5},
        )
        self.assertEqual(created.status_code, 201)
        product = created.get_json()

        first_read = self.client.get(f"/api/products/{product['id']}")
        self.assertEqual(first_read.get_json()["name"], "Caderno")
        self.assertIn(f"products:{product['id']}", self.cache.values)

        updated = self.client.put(
            f"/api/products/{product['id']}",
            json={"name": "Caderno novo", "price": 15},
        )
        self.assertEqual(updated.status_code, 200)
        self.assertNotIn(f"products:{product['id']}", self.cache.values)
        self.assertNotIn("products:list", self.cache.values)
        self.assertEqual(
            self.client.get(f"/api/products/{product['id']}").get_json()["name"],
            "Caderno novo",
        )

    def test_category_create_and_invalid_product_price(self):
        category = self.client.post(
            "/api/categories",
            json={"name": "Papelaria", "description": "Escritório"},
        )
        self.assertEqual(category.status_code, 201)
        self.assertEqual(
            self.client.get("/api/categories").get_json(),
            [category.get_json()],
        )

        invalid_product = self.client.post(
            "/api/products",
            json={"name": "Caderno", "price": -1},
        )
        self.assertEqual(invalid_product.status_code, 400)
        self.assertEqual(
            json.loads(invalid_product.data)["error"],
            "O campo 'price' não pode ser negativo.",
        )


if __name__ == "__main__":
    unittest.main()
