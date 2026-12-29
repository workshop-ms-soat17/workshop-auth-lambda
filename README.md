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

- Python 3.12, PyMySQL e PyJWT; pytest e Ruff na verificação;
- AWS: Lambda dentro da VPC, rota no API Gateway HTTP API, SSM Parameter Store e CloudWatch Logs;
- Terraform, com state remoto em S3 (chave `auth-lambda/terraform.tfstate`);
- GitHub Actions ([.github/workflows/terraform.yml](.github/workflows/terraform.yml)).

## Arquitetura

```mermaid
flowchart TB
    customer(["Cliente"])
    api["HTTP API workshop-hml<br/>(workshop-infra-k8s)"]
    subgraph repo["Criado por este repositório"]
        route["Rota<br/>POST /auth/customer"]
        fn["Lambda workshop-customer-auth<br/>Python 3.12, subnets privadas"]
        logs["CloudWatch Logs<br/>JSON, sem CPF nem token"]
        jwt["SSM: segredo do JWT"]
    end
    pwd["SSM: senha do leitor<br/>(workshop-infra-db)"]
    rds[("RDS MySQL<br/>customer_auth_view")]
    app["Aplicação no EKS<br/>(workshop-management-system)"]

    customer -->|"1. envia o CPF e<br/>recebe um JWT de 15 min"| api
    api --> route --> fn
    fn -->|"2. lê segredos"| jwt
    fn -->|"2. lê segredos"| pwd
    fn -->|"3. existe e está ativo?"| rds
    fn -.-> logs
    api -->|"4. demais chamadas,<br/>com o JWT"| app
```

A função só emite o token. Quem o valida, em cada chamada, é a aplicação. A sequência completa, com os erros, está em
[Arquitetura na nuvem e fluxos principais](https://github.com/workshop-ms-soat17/workshop-management-system/blob/dev/docs/architecture/cloud-architecture.md#3-sequência-autenticação-do-cliente-por-cpf).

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

## APIs e endereço do ambiente

- **Este endpoint no Postman:** pasta `Customer sign-in by CPF (AWS only)` da collection. Ele não aparece no Swagger,
  porque não faz parte da aplicação; o contrato é a tabela acima.
- **Postman:** [collection completa](https://github.com/workshop-ms-soat17/workshop-management-system/blob/dev/docs/api/postman/workshop-management-system.postman_collection.json) e
  [roteiro de teste](https://github.com/workshop-ms-soat17/workshop-management-system/blob/dev/docs/api/manual-testing.md).
- **Swagger UI:** `/swagger-ui.html`, com a aplicação rodando localmente
  ([como subir](https://github.com/workshop-ms-soat17/workshop-management-system#início-rápido)). O API Gateway não publica o Swagger.
- **Endereço do deploy:** muda a cada criação do ambiente, porque o laboratório é destruído ao fim de cada sessão. O
  valor atual é o output `http_api_endpoint` do `workshop-infra-k8s`.

## Segurança

- O banco é lido por um usuário **somente-leitura** (`customer_auth_reader`) com `SELECT` só na view
  `customer_auth_view` (`id`, `document`, `active`). A aplicação cria esse usuário depois das migrations.
- Segredos (chave do JWT e senha do banco) vêm de parâmetros SSM `SecureString`, lidos na primeira invocação; as
  variáveis de ambiente só trazem os **nomes** dos parâmetros.
- Os logs JSON registram resultado, `requestId` da invocação, `gatewayRequestId` do contexto
  HTTP API e `traceId` do X-Ray quando disponíveis. Falhas usam códigos controlados.
  CPF, token, senhas e detalhes de exceções ficam fora dos logs.
- O tracing fica em modo `PassThrough`: a `LabRole` do AWS Academy não tem `xray:PutTraceSegments` (conferido em
  26/12/2026) e não pode ser editada. Fora do lab, troque para `Active`. Para correlacionar a autenticação, encontre o
  `apigw-requestid` da resposta nos logs do Gateway e no campo `gatewayRequestId` da Lambda.
- O CPF vai para a consulta como parâmetro, nunca concatenado no SQL. A conexão exige TLS.

## Estrutura

```
terraform/      # função, security group, regra no SG do RDS, rota POST /auth/customer, log group
scripts/        # build-package.sh: código + dependências para a plataforma da Lambda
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

## Pipeline

| Evento | O que roda |
|---|---|
| Pull Request para `dev` ou `main` | `Terraform static checks` (`ruff`, `pytest`, `fmt`, `validate`; sem credenciais; check obrigatório) e `Terraform plan` |
| Push na `main` (merge de PR) | `apply` automático |
| **Run workflow** (`workflow_dispatch`) a partir de `dev` ou `main` | `apply` ou `destroy` |

Com o lab desligado, o `plan` é pulado com um aviso. O número da conta é mascarado nos logs e trocado por `<conta>`
no artefato do plano. `apply` e `destroy` usam o environment `hml` e nunca rodam ao mesmo tempo.

## Segredo do emissor e rotação

O secret `CUSTOMER_AUTH_JWT_SECRET` do environment `hml` **deste** repositório tem o mesmo valor do
`APP_SECURITY_CUSTOMER_AUTH_JWT_SECRET` do environment `hml` da aplicação (mínimo de 32 caracteres; diferente do
segredo dos usuários internos). O `apply` grava o valor no parâmetro SSM `/workshop/hml/customer-auth/jwt-secret`
pela CLI, fora do state do Terraform, e só quando ele mudou.

Para **rotacionar**: gere um valor novo, atualize os **dois** secrets, rode o `apply` deste repositório e o
`cd-aws.yml` da aplicação. A versão do parâmetro vira configuração da função, então a AWS descarta os ambientes
que ainda guardavam o segredo antigo em memória. Tokens emitidos antes da troca deixam de valer
(duram no máximo 15 min).

## Deploy

Ordem: `workshop-infra-k8s` → `workshop-infra-db` → aplicação (`cd-aws.yml`, que cria a view e o usuário
somente-leitura) → este repositório.

1. **Actions → Terraform → Run workflow**, branch `dev` (validação) ou `main`, `action` = `apply`.
2. O resumo da execução mostra a URL da rota. Teste no PowerShell com um CPF **gerado** de um cliente cadastrado na
   aplicação (nunca um CPF real):

```powershell
curl.exe -s -X POST "<URL do resumo>" -H "Content-Type: application/json" -d '{\"cpf\": \"<cpf gerado>\"}'
```

O próprio `apply` termina com um smoke test: envia um CPF válido e não cadastrado e espera `401`, o que prova o caminho
API → função → SSM → banco. Com `503`, o job fica vermelho: confira se a aplicação já foi implantada e rode de novo.

Resposta esperada: `200` com `token`; `401` se o cliente não existir ou estiver inativo; `400` com CPF inválido.

## Destroy (fim da sessão)

Este repositório é o **primeiro** a ser destruído: o `workshop-infra-db` recusa o destroy enquanto esta função
existir.

1. **Actions → Terraform → Run workflow**, `action` = `destroy`, `confirm` = `hml`.
2. O `destroy` apaga a função, a rota, o security group, a regra no SG do RDS e o parâmetro SSM do segredo. Leva
   cerca de 20 minutos (medido em 26/12/2026), porque a AWS libera devagar as interfaces de rede de uma função ligada
   à VPC.
3. Em seguida, destrua o `workshop-infra-db` e depois o `workshop-infra-k8s`.

## Recuperação

**Banco ou cluster destruído antes desta função** (o destroy para com "workshop-... is gone"): as pipelines
impedem essa ordem, então isso só acontece fora delas. Apague no console, nesta ordem: a função
`workshop-customer-auth`, o log group `/aws/lambda/workshop-customer-auth`, o security group `workshop-customer-auth`
(depois que as interfaces de rede da função sumirem) e o parâmetro `/workshop/hml/customer-auth/jwt-secret`. Depois
apague o objeto `auth-lambda/terraform.tfstate` do bucket.

## Documentação

A documentação transversal fica no repositório da aplicação (ADR-010, opção D2):

- [RFC-004: autenticação de cliente por CPF](https://github.com/workshop-ms-soat17/workshop-management-system/blob/dev/docs/rfc/RFC-004-autenticacao-de-cliente-por-cpf.md)
- [Feature `customer-cpf-authentication`](https://github.com/workshop-ms-soat17/workshop-management-system/tree/dev/docs/features/identity/customer-cpf-authentication)
