
locals {
  db_name = "hof"
}

# Create a random password for the MongoDB user
resource "random_password" "mongo_password" {
  length  = 32
  special = false
}


# Create a MongoDB EC2 instance
resource "aws_instance" "mongo_instance" {
  ami                    = var.ami_id
  instance_type          = var.instance_type
  key_name               = var.key_name
  subnet_id              = var.subnet_id
  vpc_security_group_ids = [var.security_group_id]

  user_data = templatefile("${path.module}/templates/user_data.sh.tftpl", {
    password = random_password.mongo_password.result
  })

  root_block_device {
    volume_size = 30
    volume_type = "gp3"
  }

  tags = { Name = "${var.name_prefix}-mongo" }
}
