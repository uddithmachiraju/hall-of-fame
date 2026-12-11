resource "aws_instance" "loadgen" {
  count = var.locust_instance_count

  ami                    = local.ami_id
  instance_type          = var.locust_instance_type
  subnet_id              = aws_subnet.a.id
  vpc_security_group_ids = [aws_security_group.loadgen.id]
  iam_instance_profile   = aws_iam_instance_profile.ec2.name
  key_name               = var.key_name
  ebs_optimized          = true
  monitoring             = true

  user_data = templatefile("${path.module}/templates/locust_user_data.sh.tftpl", {
    target_host = local.target_host
    redis_url   = local.redis_url
    mongo_uri   = local.mongo_uri
    jwt_secret  = random_password.jwt.result
  })
  user_data_replace_on_change = true

  metadata_options {
    http_endpoint = "enabled"
    http_tokens   = "required"
  }

  root_block_device {
    volume_size = var.root_volume_gb
    volume_type = "gp3"
    encrypted   = true
  }

  tags = { Name = "${var.name_prefix}-locust-${count.index + 1}", Role = "loadgen" }

  lifecycle {
    ignore_changes = [ami]
  }
}
