# workshop-auth-lambda

Função serverless de autenticação de **cliente por CPF** do sistema de gestão da oficina mecânica (Tech Challenge
SOAT, fase 3). Valida o CPF, confere se o cliente existe e está ativo e emite um JWT de papel `CUSTOMER`, válido por
15 minutos, que a aplicação aceita nas rotas de acompanhamento e de decisão de orçamento.

| Repositório | Responsabilidade |
|---|---|
| [`workshop-management-system`](https://github.com/workshop-ms-soat17/workshop-management-system) | Aplicação (Java/Spring), migrations Flyway, manifestos Kubernetes e documentação de arquitetura |
| [`workshop-infra-k8s`](https://github.com/workshop-ms-soat17/workshop-infra-k8s) | VPC, cluster EKS e o HTTP API Gateway `workshop-hml` |
| [`workshop-infra-db`](https://github.com/workshop-ms-soat17/workshop-infra-db) | Banco RDS MySQL e a senha do usuário somente-leitura desta função |
| **`workshop-auth-lambda`** (este) | Autenticação de cliente por CPF (Lambda) |

## Tecnologias

Python 3.12, PyMySQL e PyJWT; pytest e Ruff na verificação.

## Contrato

`POST /auth/customer` com corpo `{"cpf": "123.456.789-09"}` ou `{"cpf": "12345678909"}`:

| Situação | Status | Corpo |
|---|---|---|
| Cliente ativo | `200` | `{"token": "<jwt>", "role": "CUSTOMER", "expiresAt": "2026-12-15T12:15:00Z"}` |
| Corpo inválido, CPF malformado, dígitos errados ou CNPJ | `400` | `{"code": "INVALID_CPF", ...}` (o banco nem é consultado) |
| CPF sem cadastro **ou** cliente inativo | `401` | `{"code": "CUSTOMER_AUTHENTICATION_FAILED", ...}`, idêntico nos dois casos |
| Banco ou SSM indisponível | `503` | `{"code": "AUTHENTICATION_UNAVAILABLE", ...}` |

O token é HS256 com cabeçalho `kid=workshop-customer-auth` e claims `iss=workshop-customer-auth`, `sub` = ID do
cliente e `role=CUSTOMER`. A aplicação escolhe a chave pelo `kid` e recusa qualquer outro papel vindo desse emissor:
quem obtiver o segredo desta função só consegue forjar um token de cliente, nunca de administrador.

## Segurança

- O banco é lido por um usuário **somente-leitura** (`customer_auth_reader`) com `SELECT` só na view
  `customer_auth_view` (`id`, `document`, `active`). A aplicação cria esse usuário depois das migrations.
- Segredos (chave do JWT e senha do banco) vêm de parâmetros SSM `SecureString`, lidos na primeira invocação; as
  variáveis de ambiente só trazem os **nomes** dos parâmetros.
- Os logs registram o resultado, os 2 últimos dígitos do CPF e o `requestId`; nunca o CPF completo, o token ou senhas.
- O CPF vai para a consulta como parâmetro, nunca concatenado no SQL. A conexão exige TLS.

## Estrutura

```
src/auth/
  cpf.py         # normalização e dígitos verificadores, iguais ao TaxId da aplicação
  token.py       # emissão do JWT CUSTOMER
  repository.py  # consulta à view e conversão do ID BINARY(16) para UUID
  config.py      # variáveis de ambiente + parâmetros SSM
  handler.py     # entrada da Lambda e respostas 200/400/401/503
tests/           # pytest; CPFs gerados pelo algoritmo, nunca de pessoas reais
```

## Testes locais (Windows, PowerShell)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check .
.\.venv\Scripts\python.exe -m ruff format --check .
```

Os testes não precisam de banco nem de AWS: o repositório e o cliente SSM são substituídos por versões falsas.

## Documentação

A documentação transversal fica no repositório da aplicação (ADR-010, opção D2):

- [RFC-004: autenticação de cliente por CPF](https://github.com/workshop-ms-soat17/workshop-management-system/blob/dev/docs/rfc/RFC-004-autenticacao-de-cliente-por-cpf.md)
- [Feature `customer-cpf-authentication`](https://github.com/workshop-ms-soat17/workshop-management-system/tree/dev/docs/features/identity/customer-cpf-authentication)
