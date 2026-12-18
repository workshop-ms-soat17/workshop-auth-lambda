output "function_name" {
  description = "Lambda function name."
  value       = aws_lambda_function.this.function_name
}

output "customer_auth_url" {
  description = "Full URL of the sign-in route (POST)."
  value       = "${local.cluster.http_api_endpoint}/auth/customer"
}
