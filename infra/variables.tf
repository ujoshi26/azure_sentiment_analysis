variable "prefix" {
  description = "Resource name prefix (letters/numbers only, 3-10 chars)"
  type        = string
}

variable "location" {
  description = "Azure region (e.g. eastus, westus2)"
  type        = string
  default     = "eastus"
}

variable "search_sku" {
  description = "Azure AI Search SKU (free|basic|standard|standard2|... per docs)"
  type        = string
  default     = "basic"
}

variable "language_sku" {
  description = "Azure AI Language (Text Analytics) SKU"
  type        = string
  default     = "S"
}

variable "create_search_index" {
  description = "If true, will create a simple Search index via REST (requires curl)"
  type        = bool
  default     = true
}