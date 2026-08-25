# Launch StapleStack Frontend Locally on Windows
Write-Host "==================================================" -ForegroundColor Red
Write-Host "  StapleStack - Cart-to-Complete (Local Frontend) " -ForegroundColor Yellow
Write-Host "==================================================" -ForegroundColor Red

$env:PORT = "8080"
$env:ENV_PLATFORM = "local"
$env:ENABLE_TRACING = "0"
$env:ENABLE_PROFILER = "0"

# Service addresses (defaults to localhost ports)
if (-not $env:PRODUCT_CATALOG_SERVICE_ADDR) { $env:PRODUCT_CATALOG_SERVICE_ADDR = "localhost:3550" }
if (-not $env:CURRENCY_SERVICE_ADDR) { $env:CURRENCY_SERVICE_ADDR = "localhost:7000" }
if (-not $env:CART_SERVICE_ADDR) { $env:CART_SERVICE_ADDR = "localhost:7070" }
if (-not $env:RECOMMENDATION_SERVICE_ADDR) { $env:RECOMMENDATION_SERVICE_ADDR = "localhost:9000" }
if (-not $env:CHECKOUT_SERVICE_ADDR) { $env:CHECKOUT_SERVICE_ADDR = "localhost:5050" }
if (-not $env:SHIPPING_SERVICE_ADDR) { $env:SHIPPING_SERVICE_ADDR = "localhost:50051" }
if (-not $env:AD_SERVICE_ADDR) { $env:AD_SERVICE_ADDR = "localhost:9555" }
if (-not $env:RECIPE_SERVICE_ADDR) { $env:RECIPE_SERVICE_ADDR = "localhost:50055" }
if (-not $env:SHOPPING_ASSISTANT_SERVICE_ADDR) { $env:SHOPPING_ASSISTANT_SERVICE_ADDR = "localhost:8088" }

Write-Host "Frontend running at: http://localhost:$($env:PORT)" -ForegroundColor Green
Write-Host "Connected RecipeService: $($env:RECIPE_SERVICE_ADDR)" -ForegroundColor Cyan
Write-Host "Connected ProductCatalog: $($env:PRODUCT_CATALOG_SERVICE_ADDR)" -ForegroundColor Cyan
Write-Host "Connected CartService: $($env:CART_SERVICE_ADDR)" -ForegroundColor Cyan
Write-Host ""
Write-Host "Starting Go server with 'go run .'..." -ForegroundColor White

go run .

