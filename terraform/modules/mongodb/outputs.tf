output "connection_uri" {
  value     = "mongodb://hof_app:${random_password.mongo_password.result}@${aws_instance.mongo_instance.private_ip}:27017/${local.db_name}?authSource=admin"
  sensitive = true
}

output "public_ip" {
  value = aws_instance.mongo_instance.public_ip
}
