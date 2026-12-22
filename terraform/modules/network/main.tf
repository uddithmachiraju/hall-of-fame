
# VPC
resource "aws_vpc" "hof_vpc" {
  cidr_block = "10.0.0.0/16"
  tags       = { Name = "${var.name_prefix}-vpc" }
}

# Internet Gateway for the VPC
resource "aws_internet_gateway" "hof_igw" {
  vpc_id = aws_vpc.hof_vpc.id
  tags   = { Name = "${var.name_prefix}-igw" }
}

# public subnets in each availability zone
resource "aws_subnet" "public" {
  count = length(var.azs)

  vpc_id                  = aws_vpc.hof_vpc.id
  cidr_block              = cidrsubnet(aws_vpc.hof_vpc.cidr_block, 8, count.index)
  availability_zone       = var.azs[count.index]
  map_public_ip_on_launch = true

  tags = { Name = "${var.name_prefix}-public-${count.index + 1}" }
}

# Route Table for public subnets
resource "aws_route_table" "public" {
  vpc_id = aws_vpc.hof_vpc.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.hof_igw.id
  }

  tags = { Name = "${var.name_prefix}-public" }
}

# Associate public subnets with the route table
resource "aws_route_table_association" "public" {
  count = length(var.azs)

  subnet_id      = aws_subnet.public[count.index].id
  route_table_id = aws_route_table.public.id
}
