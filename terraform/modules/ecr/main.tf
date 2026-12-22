
# Private registry for the backend image.
resource "aws_ecr_repository" "this" {
  name         = "${var.name_prefix}-app"
  force_delete = true
}
