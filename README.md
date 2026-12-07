# Backend Flask com SQLite e Redis

API REST de produtos e categorias. O SQLite persiste os registros em um volume
Docker, e o Redis armazena em cache as consultas de listas e registros
individuais por 5 minutos. Criar, atualizar ou excluir dados invalida as chaves
de cache relacionadas.

## Executar

Requer Docker com o plugin Docker Compose.

```bash
docker compose up --build
```

A API fica disponível em `http://localhost:8000`. O arquivo `.env` permite
alterar a porta e a configuração do Redis. Para parar os serviços:

```bash
docker compose down
```

O volume `sqlite_data` preserva os dados SQLite mesmo depois de remover os
contêineres. Para apagar também os dados persistidos, execute
`docker compose down -v`.

## Endpoints

Todos os recursos ficam sob `/api`.

| Método | Caminho | Descrição |
| --- | --- | --- |
| GET | `/api/products` | Lista produtos |
| GET | `/api/products/<id>` | Consulta um produto |
| POST | `/api/products` | Cria produto (`name`, `price`) |
| PUT | `/api/products/<id>` | Atualiza produto (`name`, `price`) |
| DELETE | `/api/products/<id>` | Exclui produto |
| GET | `/api/categories` | Lista categorias |
| GET | `/api/categories/<id>` | Consulta uma categoria |
| POST | `/api/categories` | Cria categoria (`name`, `description`) |
| PUT | `/api/categories/<id>` | Atualiza categoria (`name`, `description`) |
| DELETE | `/api/categories/<id>` | Exclui categoria |

`description` é opcional e assume uma string vazia quando não informado.
`price` deve ser numérico e não negativo. As requisições de criação e atualização
devem usar `Content-Type: application/json`.

Exemplos:

```bash
curl -X POST http://localhost:8000/api/products \
  -H 'Content-Type: application/json' \
  -d '{"name":"Caderno","price":12.5}'

curl -X POST http://localhost:8000/api/categories \
  -H 'Content-Type: application/json' \
  -d '{"name":"Papelaria","description":"Itens de escritório"}'

curl http://localhost:8000/api/products
curl http://localhost:8000/api/categories
```

`GET /health` retorna o estado básico da aplicação.
