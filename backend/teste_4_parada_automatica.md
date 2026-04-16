# 🧪 Teste 4: Verificação Automática de Parada

## 📋 O que este teste verifica?

Após o Teste 3 (Webhook), queremos garantir que o robô **pare de cobrar** automaticamente quando uma cobrança é paga.

---

## 🔬 Como funciona a lógica?

### Query do Celery (tasks_cobranca.py)

```python
cobrancas = db.query(Cobranca).join(Cooperado).filter(
    and_(
        func.date(Cobranca.data_vencimento) == data_lembrete,
        Cobranca.status == 'PENDENTE',  # ← AQUI ESTÁ A MÁGICA!
        Cobranca.lembrete_enviado == False
    )
).all()
```

### A Mágica

Quando o Webhook (Teste 3) processa um pagamento:

```python
# No webhook, após confirmação do banco:
cobranca.status = 'PAGO'  # ← Status muda de PENDENTE para PAGO
db.commit()
```

Na próxima execução do Celery Beat:
- A query busca apenas `status == 'PENDENTE'`
- A cobrança paga tem `status == 'PAGO'`
- Portanto, ela **é ignorada automaticamente**!

---

## 🎯 Como Verificar

### Passo 1: Confirme o Teste 3 funcionou

Abra o Dashboard e verifique:
- A cobrança de teste está com status **"PAGO"**
- Uma movimentação foi criada no Ledger

### Passo 2: Simule a próxima execução do Celery

Rode manualmente a task de cobranças:

```powershell
# No terminal, com venv ativado
celery -A app.celery_app:app call app.services.tasks_cobranca.verificar_cobrancas_vencimento -a '[3]'
```

Ou aguarde o próximo ciclo automático do Celery Beat (a cada 24h).

### Passo 3: Observe os logs

No terminal do **Celery Worker**, você deve ver:

```
[COBRANÇA] 0 lembretes para enviar (vencimento em 3 dias)
```

Ou:

```
[COBRANÇA] X lembretes para enviar (vencimento em 3 dias)
```

> Se X não incluir a cobrança de teste que você pagou no Teste 3, **o teste passou!**

---

## ✅ Critérios de Aprovação

| Critério | Esperado | Status |
|----------|----------|--------|
| Cobrança paga no Teste 3 | Status = 'PAGO' | ⬜ |
| Query do Celery | Não retorna cobrança paga | ⬜ |
| Logs do Worker | "0 lembretes" ou lista sem a cobrança paga | ⬜ |
| WhatsApp | Nenhuma mensagem enviada para cobrança já paga | ⬜ |

---

## 🎓 Por que isso é importante?

### Cenário de Falha (sem este mecanismo)

```
Dia 1: Cliente recebe cobrança → Paga imediatamente
Dia 2: Sistema envia lembrete (ERRO! Já pagou!)
Dia 3: Sistema envia cobrança novamente (ERRO!)
Cliente: "Já paguei, por que estão cobrando de novo?!"
```

### Cenário de Sucesso (com este mecanismo)

```
Dia 1: Cliente recebe cobrança → Paga → Webhook atualiza status
Dia 2: Celery roda → Query ignora (status != PENDENTE)
Dia 3: Celery roda → Query ignora (status != PENDENTE)
Cliente: (silêncio - satisfação)
```

---

## 🔒 Garantia de Idempotência

O Teste 3 também garante idempotência:

```python
# No webhook:
if cobranca.status == 'PAGO':
    return {"status": "already_paid"}  # Não processa 2x!
```

Se o banco enviar o mesmo webhook 2 vezes (retry), a segunda vez é ignorada.

---

## 📝 Resumo

> **Teste 4 é automático** se o Teste 3 passou!
> 
> Ele apenas verifica que a arquitetura de "status tracking" está funcionando corretamente.

---

## 🚀 Próximo Passo

Se todos os 4 testes passaram:

1. ✅ WhatsApp linkado (Teste 1)
2. ✅ Robô sabe cobrar (Teste 2)
3. ✅ Sistema "ouve" webhooks (Teste 3)
4. ✅ Robô para de cobrar após pagamento (Teste 4)

**Seu MoneyLayer está 100% operacional!** 🎉
