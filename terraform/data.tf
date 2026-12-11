data "aws_availability_zones" "available" {
  state = "available"
}

# Latest standard Amazon Linux 2023 AMI (x86_64). Use Intel/AMD instance types (c6i, m6i), not Graviton.
data "aws_ami" "al2023" {
  most_recent = true
  owners      = ["amazon"]

  filter {
    name   = "name"
    values = ["al2023-ami-2023.*-x86_64"]
  }

  filter {
    name   = "architecture"
    values = ["x86_64"]
  }

  filter {
    name   = "virtualization-type"
    values = ["hvm"]
  }
}
