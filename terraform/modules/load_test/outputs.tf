output "instance_id" {
  value = aws_instance.load_test.id
}

output "public_ip" {
  value = aws_instance.load_test.public_ip
}
