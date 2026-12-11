resource "aws_ecr_repository" "app" {
  name         = "${var.name_prefix}-app"
  force_delete = true # test environment: allow `terraform destroy` even if images exist

  image_scanning_configuration {
    scan_on_push = true
  }
}
