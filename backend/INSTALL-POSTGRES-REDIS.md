# Guia de Instalação PostgreSQL + Redis (Windows)

## Opção 1: Instaladores Windows (Recomendado para Produção)

### PostgreSQL

1. **Download**: https://www.postgresql.org/download/windows/
2. **Execute o instalador** (postgresql-15.x-x64.exe)
3. **Configuração**:
   - Porta: `5432`
   - Senha superuser: `sua_senha_aqui`
   - Locale: Portuguese, Brazil
4. **Componentes**: Marque pgAdmin 4 (interface gráfica)
5. **Após instalação**, crie o banco:
   ```sql
   CREATE DATABASE moneylayer;
   CREATE USER moneylayer WITH PASSWORD 'senha_segura';
   GRANT ALL PRIVILEGES ON DATABASE moneylayer TO moneylayer;
   ```

### Redis

1. **Download**: https://github.com/microsoftarchive/redis/releases
   - Arquivo: `Redis-x64-3.0.504.msi`
2. **Execute o instalador**
3. **Redis vai rodar como serviço** na porta 6379

## Opção 2: Docker (Mais fácil, recomendado para DEV)

```bash
# PostgreSQL
docker run -d --name postgres \
  -p 5432:5432 \
  -e POSTGRES_USER=moneylayer \
  -e POSTGRES_PASSWORD=senha_segura \
  -e POSTGRES_DB=moneylayer \
  -v postgres_data:/var/lib/postgresql/data \
  postgres:15

# Redis
docker run -d --name redis \
  -p 6379:6379 \
  -v redis_data:/data \
  redis:7 redis-server --appendonly yes
```

## Configuração do .env

Após instalar, descomente no `.env`:

```bash
DATABASE_URL=postgresql://moneylayer:senha_segura@localhost:5432/moneylayer
REDIS_URL=redis://localhost:6379/0
```

## Verificação

```powershell
# Teste PostgreSQL
psql -h localhost -U moneylayer -d moneylayer -c "SELECT version();"

# Teste Redis
redis-cli ping
# Deve retornar: PONG
```

## Migração de SQLite para PostgreSQL

Quando quiser migrar os dados:

1. Exporte do SQLite:
   ```bash
   sqlite3 moneylayer.db .dump > dump.sql
   ```

2. Ajuste o dump para PostgreSQL (remove comandos SQLite-only)

3. Importe para PostgreSQL:
   ```bash
   psql -h localhost -U moneylayer -d moneylayer < dump.sql
   ```

## Troubleshooting

**Erro "Connection refused"**:
- PostgreSQL: Verifique se o serviço está rodando
  - Win+R → `services.msc` → procure "postgresql-x64-15"
- Redis: Verifique se o serviço está rodando
  - Win+R → `services.msc` → procure "Redis"

**Firewall**:
- Adicione exceções para portas 5432 (PostgreSQL) e 6379 (Redis)
