output "dashboard_url" {
  description = "Public read-only dashboard."
  value       = "https://${local.site_address}/superset/dashboard/dhis2-health/"
}

output "site_address" {
  value = local.site_address
}

output "instance_id" {
  value = aws_instance.app.id
}

output "public_ip" {
  value = aws_eip.web.public_ip
}

output "shell_command" {
  description = "Open a shell on the server without SSH."
  value       = "aws ssm start-session --region ${var.region} --target ${aws_instance.app.id}"
}

output "admin_password_command" {
  description = "Read the Superset admin password."
  value       = "aws ssm get-parameter --region ${var.region} --name ${local.param_prefix}/SUPERSET_ADMIN_PASSWORD --with-decryption --query Parameter.Value --output text"
}

output "region" {
  value = var.region
}
