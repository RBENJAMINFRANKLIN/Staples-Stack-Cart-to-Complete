#!/usr/bin/env bash
# Launch StapleStack Frontend Locally

echo "=================================================="
echo "  StapleStack - Cart-to-Complete (Local Frontend) "
echo "=================================================="

export PORT="${PORT:-8080}"
export ENV_PLATFORM="local"
export ENABLE_TRACING="0"
export ENABLE_PROFILER="0"

export PRODUCT_CATALOG_SERVICE_ADDR="${PRODUCT_CATALOG_SERVICE_ADDR:-localhost:3550}"
export CURRENCY_SERVICE_ADDR="${CURRENCY_SERVICE_ADDR:-localhost:7000}"
export CART_SERVICE_ADDR="${CART_SERVICE_ADDR:-localhost:7070}"
export RECOMMENDATION_SERVICE_ADDR="${RECOMMENDATION_SERVICE_ADDR:-localhost:9000}"
export CHECKOUT_SERVICE_ADDR="${CHECKOUT_SERVICE_ADDR:-localhost:5050}"
export SHIPPING_SERVICE_ADDR="${SHIPPING_SERVICE_ADDR:-localhost:50051}"
export AD_SERVICE_ADDR="${AD_SERVICE_ADDR:-localhost:9555}"
export RECIPE_SERVICE_ADDR="${RECIPE_SERVICE_ADDR:-localhost:50055}"
export SHOPPING_ASSISTANT_SERVICE_ADDR="${SHOPPING_ASSISTANT_SERVICE_ADDR:-localhost:8088}"

echo "Frontend starting on http://localhost:${PORT}"
go run .

