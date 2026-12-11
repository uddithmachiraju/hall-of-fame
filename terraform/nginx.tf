# Fixed mode only: a single nginx instance load-balances across the app instances.
resource "aws_instance" "nginx" {
  count = var.enable_autoscaling ? 0 : 1

  ami                    = local.ami_id
  instance_type          = var.nginx_instance_type
  subnet_id              = aws_subnet.a.id
  vpc_security_group_ids = [aws_security_group.nginx.id]
  iam_instance_profile   = aws_iam_instance_profile.ec2.name
  key_name               = var.key_name
  ebs_optimized          = true
  monitoring             = true

  user_data = templatefile("${path.module}/templates/nginx_user_data.sh.tftpl", {
    nginx_conf_b64 = base64encode(templatefile("${path.module}/templates/nginx.conf.tftpl", {
      app_ips = aws_instance.app[*].private_ip
    }))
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

  tags = { Name = "${var.name_prefix}-nginx", Role = "nginx" }

  lifecycle {
    ignore_changes = [ami]
  }
}

# Fixed public address for the nginx instance, so the host in your load script survives instance replacement.
resource "aws_eip" "nginx" {
  count = var.enable_autoscaling ? 0 : 1

  domain   = "vpc"
  instance = aws_instance.nginx[0].id

  tags = { Name = "${var.name_prefix}-nginx" }

  depends_on = [aws_internet_gateway.main]
}
