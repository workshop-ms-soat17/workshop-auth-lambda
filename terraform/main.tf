provider "aws" {
  region = var.region

  default_tags {
    tags = {
      Project   = "workshop-management-system"
      Stack     = "aws-auth-lambda"
      ManagedBy = "terraform"
    }
  }
}

# Network, API and database facts come from the other states instead of being copied by hand, which also fixes the
# order: this stack is applied last and destroyed first (the pipelines check it).
data "terraform_remote_state" "cluster" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = "infra-k8s/terraform.tfstate"
    region = var.region
  }
}

data "terraform_remote_state" "database" {
  backend = "s3"
  config = {
    bucket = var.state_bucket
    key    = "infra-db/terraform.tfstate"
    region = var.region
  }
}

locals {
  cluster       = data.terraform_remote_state.cluster.outputs
  database      = data.terraform_remote_state.database.outputs
  function_name = "workshop-customer-auth"
}

# The Learner Lab forbids creating IAM roles; LabRole already allows reading SSM and attaching the function to the VPC.
data "aws_iam_role" "lab_role" {
  name = "LabRole"
}

### Network ###

resource "aws_security_group" "lambda" {
  name        = "workshop-customer-auth"
  description = "CPF authentication Lambda: MySQL to the RDS and HTTPS to SSM only"
  vpc_id      = local.cluster.vpc_id
}

resource "aws_vpc_security_group_egress_rule" "mysql" {
  security_group_id            = aws_security_group.lambda.id
  referenced_security_group_id = local.database.rds_security_group_id
  ip_protocol                  = "tcp"
  from_port                    = 3306
  to_port                      = 3306
  description                  = "MySQL to the RDS"
}

# SSM is reached through the NAT Gateway: there is no VPC endpoint (each one costs per hour, RFC-003).
resource "aws_vpc_security_group_egress_rule" "https" {
  security_group_id = aws_security_group.lambda.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
  description       = "HTTPS to SSM through the NAT Gateway"
}

# Lives in this stack, not in workshop-infra-db: it is removed with the Lambda, before the database (D7).
resource "aws_vpc_security_group_ingress_rule" "rds_from_lambda" {
  security_group_id            = local.database.rds_security_group_id
  referenced_security_group_id = aws_security_group.lambda.id
  ip_protocol                  = "tcp"
  from_port                    = 3306
  to_port                      = 3306
  description                  = "MySQL from the CPF authentication Lambda"
}

### Function ###

# Zip of the folder built by the pipeline. The hash changes only when the code or a dependency changes, so an apply
# without changes does not publish a new version of the function.
data "archive_file" "package" {
  type        = "zip"
  source_dir  = var.package_dir
  output_path = "${path.module}/../build/lambda.zip"
}

# Created before the function so the first cold start already logs here, with the retention below (the function
# would otherwise create a group that never expires).
resource "aws_cloudwatch_log_group" "lambda" {
  name              = "/aws/lambda/${local.function_name}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "this" {
  function_name    = local.function_name
  description      = "Customer sign-in by CPF: issues a 15-minute CUSTOMER token (customer-cpf-authentication)."
  role             = data.aws_iam_role.lab_role.arn
  runtime          = "python3.12"
  architectures    = ["x86_64"]
  handler          = "auth.handler.handler"
  filename         = data.archive_file.package.output_path
  source_code_hash = data.archive_file.package.output_base64sha256
  memory_size      = 256
  timeout          = 10

  # PassThrough: the AWS Academy LabRole cannot call xray:PutTraceSegments and its policies cannot be edited, so
  # Active would make the function creation fail. Correlation relies on the API Gateway and Lambda request IDs.
  tracing_config {
    mode = "PassThrough"
  }

  vpc_config {
    subnet_ids         = local.cluster.private_subnet_ids
    security_group_ids = [aws_security_group.lambda.id]
  }

  # Names only: the secrets stay in SSM SecureString and are read at cold start, because environment variables are
  # visible to anyone who opens the function in the console.
  environment {
    variables = {
      DB_HOST               = local.database.db_address
      DB_PORT               = tostring(local.database.db_port)
      DB_NAME               = local.database.database_name
      DB_USER               = local.database.db_reader_username
      DB_PASSWORD_PARAMETER = local.database.db_reader_password_parameter
      JWT_SECRET_PARAMETER  = var.jwt_secret_parameter
      TOKEN_TTL_SECONDS     = "900"
      # Not read by the code. Warm environments keep the secret in memory, so a rotated secret would go on signing
      # with the old value for hours; changing this value makes AWS replace every environment of the function.
      JWT_SECRET_VERSION = var.jwt_secret_version
    }
  }

  depends_on = [aws_cloudwatch_log_group.lambda, aws_vpc_security_group_ingress_rule.rds_from_lambda]
}

### Route in the HTTP API of workshop-infra-k8s ###

resource "aws_apigatewayv2_integration" "lambda" {
  api_id                 = local.cluster.http_api_id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.this.invoke_arn
  payload_format_version = "2.0"
  timeout_milliseconds   = 10000
}

# Public by design: it is the sign-in itself. Abuse is limited by the stage throttling in workshop-infra-k8s.
resource "aws_apigatewayv2_route" "customer_auth" {
  api_id    = local.cluster.http_api_id
  route_key = "POST /auth/customer"
  target    = "integrations/${aws_apigatewayv2_integration.lambda.id}"
}

# Only this API, on this method and path, may invoke the function: not another API of the account, not another route.
resource "aws_lambda_permission" "api_gateway" {
  statement_id  = "AllowHttpApiCustomerAuth"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.this.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${local.cluster.http_api_execution_arn}/*/POST/auth/customer"
}
