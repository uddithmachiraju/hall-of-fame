output "vpc_id" {
  value = aws_vpc.hof-vpc.id
}

output "public_subnet_ids" {
  value = aws_subnet.public[*].id

  depends_on = [aws_route_table_association.public]
}
