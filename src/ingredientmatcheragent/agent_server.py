#!/usr/bin/env python3
"""
Ingredient Matcher Agent Server
Uses proper A2A SDK for agent-to-agent communication
"""
import logging
import uvicorn
from a2a.server.apps import A2AStarletteApplication
from a2a.server.request_handlers import DefaultRequestHandler
from a2a.server.tasks import InMemoryTaskStore
from a2a.server.agent_execution import AgentExecutor, RequestContext
from a2a.server.events import EventQueue
from a2a.types import (
    AgentCapabilities,
    AgentCard,
    AgentSkill,
    TaskState,
    UnsupportedOperationError,
)
from a2a.utils import new_agent_text_message, new_task
from a2a.utils.errors import ServerError
import json
import grpc
import sys
import os
import httpx
import asyncio

# Import generated proto files
import demo_pb2
import demo_pb2_grpc

# Set up logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


class IngredientMatcherExecutor(AgentExecutor):
    """Agent executor for ingredient matching"""

    def __init__(self):
        super().__init__()

    async def execute(
        self,
        context: RequestContext,
        event_queue: EventQueue,
    ) -> None:
        """Execute the ingredient matching task"""
        try:
            # Get user input from context
            user_message = context.get_user_input()
            logger.info(f"[SEARCH] [INGREDIENT_MATCHER] Processing: {user_message}")

            # Get or create task
            task = context.current_task
            if not task:
                task = new_task(context.message)
                await event_queue.enqueue_event(task)

            # Process the message and match ingredients
            response_text = await self.match_ingredients_from_text(user_message)

            # Send completion event
            from a2a.utils import completed_task, new_artifact
            from a2a.types import Part, TextPart

            completed = completed_task(
                task.id,
                task.context_id,
                [
                    new_artifact(
                        [Part(root=TextPart(text=response_text))],
                        "ingredient_match_result",
                    )
                ],
                [context.message],
            )
            await event_queue.enqueue_event(completed)

        except Exception as e:
            logger.error(f"Error processing message: {e}")
            # Send error status
            from a2a.server.tasks import TaskUpdater

            updater = TaskUpdater(event_queue, context.task_id, context.context_id)
            await updater.update_status(
                TaskState.failed,
                new_agent_text_message(
                    f"Error matching ingredients: {str(e)}",
                    context.context_id,
                    context.task_id,
                ),
                final=True,
            )

    async def cancel(self, context: RequestContext, event_queue: EventQueue) -> None:
        """Cancel the execution - not supported"""
        raise ServerError(error=UnsupportedOperationError())

    async def match_ingredients_from_text(self, text: str) -> str:
        """Extract ingredients from text and match to product IDs using ProductCatalogService"""
        try:
            logger.info(f"[SEARCH] [INGREDIENT_MATCHER] Processing text: {text}")

            # Parse ingredients from the input text
            ingredients = self._parse_ingredients(text)
            logger.info(f"[SEARCH] [INGREDIENT_MATCHER] Extracted ingredients: {ingredients}")

            if not ingredients:
                return json.dumps(
                    {
                        "error": "No ingredients found in message",
                        "message": text,
                        "matched_products": [],
                    }
                )

            # Match ingredients to products using ProductCatalogService
            matched_products = []
            unmatched_ingredients = []
            
            for ingredient in ingredients:
                products = await self._search_products(ingredient)
                if products:
                    matched_products.extend(products)
                else:
                    unmatched_ingredients.append(ingredient)

            result = {
                "matched_ingredients": [ingredient for ingredient in ingredients if ingredient not in unmatched_ingredients],
                "unmatched_ingredients": unmatched_ingredients,
                "product_ids": [p["id"] for p in matched_products],
                "products": matched_products,
                "message": f"Successfully matched {len(ingredients) - len(unmatched_ingredients)} of {len(ingredients)} ingredients to {len(matched_products)} products",
            }

            logger.info(f"[SEARCH] [INGREDIENT_MATCHER] Final result: {result}")
            return json.dumps(result)

        except Exception as e:
            logger.error(f"Error in ingredient matching: {e}")
            return json.dumps({"error": str(e), "matched_products": []})

    def _parse_ingredients(self, text: str) -> list:
        """Parse ingredients from text input and clean modifier words"""
        import re
        
        def clean_ingredient_name(ingredient: str) -> str:
            """Remove cooking modifiers and preparation words from ingredient names"""
            # List of modifiers to remove
            modifiers = [
                # Preparation methods
                r'\b(?:fresh|grated|chopped|diced|sliced|minced|crushed|ground|whole)\b',
                r'\b(?:thinly|finely|coarsely|roughly)\s+(?:sliced|chopped|diced|minced)\b',
                r'\b(?:cut\s+into\s+(?:strips|pieces|chunks))\b',
                r'\b(?:mixed|large|small|medium)\b',
                # Remove "into strips", "thinly sliced", etc.
                r'\s+(?:cut\s+into\s+strips|thinly\s+sliced|finely\s+chopped)\b',
            ]
            
            cleaned = ingredient
            for modifier_pattern in modifiers:
                cleaned = re.sub(modifier_pattern, '', cleaned, flags=re.IGNORECASE)
            
            # Clean up extra spaces and capitalize properly
            cleaned = ' '.join(cleaned.split())  # Remove extra spaces
            return cleaned.strip()

        # Map of search terms to actual product names in the Staples Advantage catalog
        ingredient_mapping = {
            # Coffee & Breakroom
            "coffee maker": "Keurig K-Elite Single-Serve Coffee Maker",
            "keurig": "Keurig K-Elite Single-Serve Coffee Maker",
            "commercial brewer": "Bunn Commercial 12-Cup Drip Coffee Brewer",
            "bunn brewer": "Bunn Commercial 12-Cup Drip Coffee Brewer",
            "starbucks pike place": "Starbucks Pike Place Roast Ground Coffee, 12 oz Bag",
            "pike place": "Starbucks Pike Place Roast Ground Coffee, 12 oz Bag",
            "starbucks ground coffee": "Starbucks Pike Place Roast Ground Coffee, 12 oz Bag",
            "ground coffee": "Starbucks Pike Place Roast Ground Coffee, 12 oz Bag",
            "coffee 12 oz": "Starbucks Pike Place Roast Ground Coffee, 12 oz Bag",
            "bulk coffee": "Staples Commercial Roast Ground Coffee, 2 lb Bulk Bag",
            "commercial roast": "Staples Commercial Roast Ground Coffee, 2 lb Bulk Bag",
            "bulk ground coffee": "Staples Commercial Roast Ground Coffee, 2 lb Bulk Bag",
            "coffee 2 lb": "Staples Commercial Roast Ground Coffee, 2 lb Bulk Bag",
            "cone filters": "Melitta #4 Cone Coffee Filters, 40/Box",
            "coffee filters": "Melitta #4 Cone Coffee Filters, 40/Box",
            "#4 coffee filters": "Melitta #4 Cone Coffee Filters, 40/Box",
            "filters": "Melitta #4 Cone Coffee Filters, 40/Box",
            "commercial filters": "Commercial 12-Cup Urn Coffee Filters, 1000/Case",
            "urn filters": "Commercial 12-Cup Urn Coffee Filters, 1000/Case",
            "commercial coffee filters": "Commercial 12-Cup Urn Coffee Filters, 1000/Case",
            "ceramic mug": "Staples Classic Ceramic Reusable Mug, 14 oz",
            "reusable mug": "Staples Classic Ceramic Reusable Mug, 14 oz",
            "mug": "Staples Classic Ceramic Reusable Mug, 14 oz",
            "insulated cups": "Dixie PerfecTouch 12 oz Insulated Paper Hot Cups, 300/Case",
            "paper cups": "Dixie PerfecTouch 12 oz Insulated Paper Hot Cups, 300/Case",
            "hot cups": "Dixie PerfecTouch 12 oz Insulated Paper Hot Cups, 300/Case",
            "cups": "Dixie PerfecTouch 12 oz Insulated Paper Hot Cups, 300/Case",
            "creamer bottle": "Nestle Coffee-mate Liquid Creamer Bottle, 16 oz",
            "liquid creamer": "Nestle Coffee-mate Liquid Creamer Bottle, 16 oz",
            "coffee-mate creamer": "Nestle Coffee-mate Liquid Creamer Bottle, 16 oz",
            "creamer jar": "Nestle Coffee-mate Liquid Creamer Bottle, 16 oz",
            "creamer singles": "Coffee-mate Liquid Creamer Singles (Original), 100/Box",
            "creamer packets": "Coffee-mate Liquid Creamer Singles (Original), 100/Box",
            "single-serve creamer": "Coffee-mate Liquid Creamer Singles (Original), 100/Box",
            "creamer": "Nestle Coffee-mate Liquid Creamer Bottle, 16 oz",
            "sugar canister": "Domino Pure Cane Sugar Canister, 20 oz",
            "cane sugar": "Domino Pure Cane Sugar Canister, 20 oz",
            "sugar jar": "Domino Pure Cane Sugar Canister, 20 oz",
            "sugar packets": "Domino Pure Cane Sugar Packets, 500/Box",
            "single-serve sugar": "Domino Pure Cane Sugar Packets, 500/Box",
            "sugar": "Domino Pure Cane Sugar Canister, 20 oz",
            "stir sticks": "Staples 7.5\" Wooden Beverage Stir Sticks, 1000/Box",
            "wooden stir sticks": "Staples 7.5\" Wooden Beverage Stir Sticks, 1000/Box",
            "stirrers": "Staples 7.5\" Wooden Beverage Stir Sticks, 1000/Box",

            # Cleaning & Facilities
            "mop bucket": "Rubbermaid WaveBrake Heavy-Duty Mop Bucket & Wringer, 35 Qt",
            "wavebrake": "Rubbermaid WaveBrake Heavy-Duty Mop Bucket & Wringer, 35 Qt",
            "string mop": "Rubbermaid Commercial Looped-End Cotton String Mop Head",
            "mop head": "Rubbermaid Commercial Looped-End Cotton String Mop Head",
            "mop": "Rubbermaid Commercial Looped-End Cotton String Mop Head",
            "disinfectant spray": "Clorox Disinfecting All-Purpose Cleaner Spray, 32 oz",
            "clorox spray": "Clorox Disinfecting All-Purpose Cleaner Spray, 32 oz",
            "all-purpose cleaner": "Clorox Disinfecting All-Purpose Cleaner Spray, 32 oz",
            "cleaner spray": "Clorox Disinfecting All-Purpose Cleaner Spray, 32 oz",
            "cleaner concentrate": "Simple Green Industrial Multi-Surface Cleaner Concentrate, 1 Gal",
            "industrial cleaner": "Simple Green Industrial Multi-Surface Cleaner Concentrate, 1 Gal",
            "simple green": "Simple Green Industrial Multi-Surface Cleaner Concentrate, 1 Gal",
            "trash bags": "Glad ForceFlex Heavy-Duty 30-Gallon Trash Bags, 50/Box",
            "glad trash bags": "Glad ForceFlex Heavy-Duty 30-Gallon Trash Bags, 50/Box",
            "contractor bags": "Staples Contractor Grade 55-Gallon Drum Liners, 100/Case",
            "drum liners": "Staples Contractor Grade 55-Gallon Drum Liners, 100/Case",
            "heavy duty trash bags": "Staples Contractor Grade 55-Gallon Drum Liners, 100/Case",
            "paper towels": "Scott Multifold Commercial Paper Towels, 4000 Sheets/Case",
            "multifold paper towels": "Scott Multifold Commercial Paper Towels, 4000 Sheets/Case",
            "scott paper towels": "Scott Multifold Commercial Paper Towels, 4000 Sheets/Case",
            "nitrile gloves": "Staples Heavy-Duty Powder-Free Nitrile Gloves, Large, 100/Box",
            "gloves": "Staples Heavy-Duty Powder-Free Nitrile Gloves, Large, 100/Box",

            # Shipping & Packaging
            "tape gun": "Scotch Heavy Duty Packaging Tape Dispenser Gun",
            "tape dispenser": "Scotch Heavy Duty Packaging Tape Dispenser Gun",
            "packaging tape": "Scotch Tough Grip Heavy Duty Packaging Tape, 6 Rolls",
            "packing tape": "Scotch Tough Grip Heavy Duty Packaging Tape, 6 Rolls",
            "scotch tape": "Scotch Tough Grip Heavy Duty Packaging Tape, 6 Rolls",
            "shipping boxes": "Staples 14\" x 14\" x 14\" Corrugated Shipping Boxes, 25/Bundle",
            "corrugated boxes": "Staples 14\" x 14\" x 14\" Corrugated Shipping Boxes, 25/Bundle",
            "boxes": "Staples 14\" x 14\" x 14\" Corrugated Shipping Boxes, 25/Bundle",
            "bubble wrap": "Staples 12\" x 100' Perforated Cushioning Bubble Wrap Roll",
            "cushioning roll": "Staples 12\" x 100' Perforated Cushioning Bubble Wrap Roll",
            "shipping labels": "Avery Direct Thermal 4\" x 6\" Shipping Address Labels, 500/Roll",
            "thermal labels": "Avery Direct Thermal 4\" x 6\" Shipping Address Labels, 500/Roll",
            "labels": "Avery Direct Thermal 4\" x 6\" Shipping Address Labels, 500/Roll",
            "sharpie": "Sharpie Industrial Extra Tough Permanent Markers, Black, 4/Pack",
            "permanent markers": "Sharpie Industrial Extra Tough Permanent Markers, Black, 4/Pack",
            "markers": "Sharpie Industrial Extra Tough Permanent Markers, Black, 4/Pack",

            # Office & Desk
            "whiteboard": "Quartet Magnetic Dry-Erase Whiteboard, 4' x 3' Aluminum Frame",
            "dry erase board": "Quartet Magnetic Dry-Erase Whiteboard, 4' x 3' Aluminum Frame",
            "expo markers": "Expo Low Odor Chisel Tip Dry Erase Markers, Assorted 4/Pack",
            "dry erase markers": "Expo Low Odor Chisel Tip Dry Erase Markers, Assorted 4/Pack",
            "board cleaner": "Expo Dry-Erase Board Cleaner Spray (8 oz) & Microfiber Eraser Kit",
            "whiteboard kit": "Expo Dry-Erase Board Cleaner Spray (8 oz) & Microfiber Eraser Kit",
            "copy paper": "Staples Multiuse 20 lb Copy Paper, 8.5\" x 11\", 10 Reams/Case (5000 Sheets)",
            "paper": "Staples Multiuse 20 lb Copy Paper, 8.5\" x 11\", 10 Reams/Case (5000 Sheets)",
            "surge protector": "Tripp Lite Heavy-Duty 6-Outlet Surge Protector Power Strip, 6 ft Cord",
            "power strip": "Tripp Lite Heavy-Duty 6-Outlet Surge Protector Power Strip, 6 ft Cord",
            "monitor arm": "Staples Ergonomic Single Monitor Adjustable Desk Mount Arm",
        }

        found_ingredients = []
        
        # Extract comma-separated ingredients using regex
        import re
        
        # Extract the ingredient list part after "cart (serves X):" or "Check ingredient availability:"
        match = re.search(r'cart \(serves \d+\):\s*(.+)', text, re.IGNORECASE)
        if not match:
            # Try the "Check ingredient availability:" pattern
            match = re.search(r'check ingredient availability:\s*(.+)', text, re.IGNORECASE)
        
        if match:
            ingredient_text = match.group(1)
            # Split by comma and clean up
            raw_ingredients = [item.strip() for item in ingredient_text.split(',')]
            
            for raw_ingredient in raw_ingredients:
                # Remove quantity prefixes like "1 bag", "3 boxes", "1 case", "2 cups", "1 lb", etc.
                clean_ingredient = re.sub(r'^\d+(?:\.\d+)?\s+(?:bags?|bag|boxes?|box|cases?|case|packs?|pack|rolls?|roll|bottles?|bottle|canisters?|canister|jugs?|jug|bundles?|bundle|units?|unit|cups?|tablespoons?|tbsp|teaspoons?|tsp|pounds?|pound|lbs?|lb|ounces?|ounce|oz|pieces?|piece|cloves?|clove|slices?|slice|cans?|can|packages?|package|pkg)\s+', '', raw_ingredient, flags=re.IGNORECASE)
                
                # Clean modifiers from ingredient name
                clean_ingredient = clean_ingredient_name(clean_ingredient)
                
                if clean_ingredient:
                    # Check if this matches any of our mapped ingredients (case insensitive)
                    normalized_ingredient = clean_ingredient.lower()
                    mapped_ingredient = None
                    
                    # Try exact match first
                    if normalized_ingredient in ingredient_mapping:
                        mapped_ingredient = ingredient_mapping[normalized_ingredient]
                    else:
                        # Try partial matches (search term contained in ingredient)
                        for search_term, product_name in ingredient_mapping.items():
                            if search_term in normalized_ingredient:
                                mapped_ingredient = product_name
                                break
                    
                    if mapped_ingredient:
                        if mapped_ingredient not in found_ingredients:
                            found_ingredients.append(mapped_ingredient)
                    else:
                        # Add cleaned ingredient as-is to preserve it for processing
                        if clean_ingredient not in found_ingredients:
                            found_ingredients.append(clean_ingredient)
        else:
            # Fallback: if no specific pattern found, try to extract from comma-separated text
            # This handles cases where the input format might be different
            if ',' in text:
                raw_ingredients = [item.strip() for item in text.split(',')]
                for raw_ingredient in raw_ingredients:
                    # Remove quantity prefixes
                    clean_ingredient = re.sub(r'^\d+(?:\.\d+)?\s+(?:cups?|tablespoons?|tbsp|teaspoons?|tsp|pounds?|pound|lbs?|lb|ounces?|ounce|oz|pieces?|piece|cloves?|clove|slices?|slice|cans?|can|packages?|package|pkg)\s+', '', raw_ingredient, flags=re.IGNORECASE)
                    clean_ingredient = clean_ingredient_name(clean_ingredient)
                    
                    if clean_ingredient:
                        # Check mappings
                        normalized_ingredient = clean_ingredient.lower()
                        mapped_ingredient = None
                        
                        if normalized_ingredient in ingredient_mapping:
                            mapped_ingredient = ingredient_mapping[normalized_ingredient]
                        else:
                            for search_term, product_name in ingredient_mapping.items():
                                if search_term in normalized_ingredient:
                                    mapped_ingredient = product_name
                                    break
                        
                        if mapped_ingredient:
                            if mapped_ingredient not in found_ingredients:
                                found_ingredients.append(mapped_ingredient)
                        else:
                            if clean_ingredient not in found_ingredients:
                                found_ingredients.append(clean_ingredient)

        logger.info(f"[SEARCH] [INGREDIENT_MATCHER] Extracted ingredients: {found_ingredients}")
        return found_ingredients

    async def _search_products(self, ingredient: str) -> list:
        """Search for products matching an ingredient using ProductCatalogService gRPC"""
        try:
            # Connect to ProductCatalogService
            service_host = os.environ.get(
                "PRODUCTCATALOG_SERVICE_HOST", "productcatalogservice"
            )
            service_port = os.environ.get("PRODUCTCATALOG_SERVICE_PORT", "3550")
            channel_address = f"{service_host}:{service_port}"

            logger.info(
                f"[SEARCH] [INGREDIENT_MATCHER] Connecting to ProductCatalog at {channel_address}"
            )

            with grpc.insecure_channel(channel_address) as channel:
                stub = demo_pb2_grpc.ProductCatalogServiceStub(channel)

                # Search for products matching the ingredient
                request = demo_pb2.SearchProductsRequest(query=ingredient)
                response = stub.SearchProducts(request)

                products = []
                for product in response.results:
                    products.append(
                        {
                            "id": product.id,
                            "name": product.name,
                            "description": product.description,
                            "price": f"${product.price_usd.units}.{product.price_usd.nanos//10000000:02d}",
                            "categories": list(product.categories),
                        }
                    )

                logger.info(
                    f"[SEARCH] [INGREDIENT_MATCHER] Found {len(products)} products for '{ingredient}'"
                )
                return products

        except Exception as e:
            logger.error(f"Error searching products for '{ingredient}': {e}")
            # Fallback to mock if gRPC fails
            return self._mock_search_products(ingredient)

    def _mock_search_products(self, ingredient: str) -> list:
        """Mock product search for fallback when gRPC is not available"""
        # Simple mock mapping of Staples StapleStack office/breakroom supplies
        mock_products = {
            "Starbucks Pike Place Roast Ground Coffee, 12 oz Bag": [
                {
                    "id": "COFFEE-12OZ-01",
                    "name": "Starbucks Pike Place Roast Ground Coffee, 12 oz Bag",
                    "description": "Smooth and balanced medium-roast ground coffee",
                    "price": "$9.99",
                }
            ],
            "Melitta #4 Cone Coffee Filters, 40/Box": [
                {
                    "id": "FILTERS-40CT-01",
                    "name": "Melitta #4 Cone Coffee Filters, 40/Box",
                    "description": "Standard cone coffee filters, pack of 40",
                    "price": "$3.49",
                }
            ],
            "Staples Classic Ceramic Reusable Mug, 14 oz": [
                {
                    "id": "MUG-CERAMIC-01",
                    "name": "Staples Classic Ceramic Reusable Mug, 14 oz",
                    "description": "Reusable ceramic office mug",
                    "price": "$4.99",
                }
            ],
            "Clorox Disinfecting All-Purpose Cleaner Spray, 32 oz": [
                {
                    "id": "CLEANER-SPRAY-01",
                    "name": "Clorox Disinfecting All-Purpose Cleaner Spray, 32 oz",
                    "description": "Disinfecting all-purpose cleaner spray",
                    "price": "$5.49",
                }
            ],
            "Glad ForceFlex Heavy-Duty 30-Gallon Trash Bags, 50/Box": [
                {
                    "id": "TRASHBAGS-30GAL-01",
                    "name": "Glad ForceFlex Heavy-Duty 30-Gallon Trash Bags, 50/Box",
                    "description": "Heavy-duty 30-gallon trash bags, 50 count",
                    "price": "$21.99",
                }
            ],
            "Scott Multifold Commercial Paper Towels, 4000 Sheets/Case": [
                {
                    "id": "PAPERTOWELS-4000-01",
                    "name": "Scott Multifold Commercial Paper Towels, 4000 Sheets/Case",
                    "description": "Commercial multifold paper towels, case of 4000 sheets",
                    "price": "$34.99",
                }
            ],
            "Staples Heavy-Duty Powder-Free Nitrile Gloves, Large, 100/Box": [
                {
                    "id": "GLOVES-NITRILE-L-01",
                    "name": "Staples Heavy-Duty Powder-Free Nitrile Gloves, Large, 100/Box",
                    "description": "Powder-free nitrile gloves, large, box of 100",
                    "price": "$14.99",
                }
            ],
            "Scotch Tough Grip Heavy Duty Packaging Tape, 6 Rolls": [
                {
                    "id": "TAPE-PACKAGING-01",
                    "name": "Scotch Tough Grip Heavy Duty Packaging Tape, 6 Rolls",
                    "description": "Heavy-duty packaging tape, 6-roll pack",
                    "price": "$18.99",
                }
            ],
            "Staples 14\" x 14\" x 14\" Corrugated Shipping Boxes, 25/Bundle": [
                {
                    "id": "BOXES-SHIPPING-01",
                    "name": "Staples 14\" x 14\" x 14\" Corrugated Shipping Boxes, 25/Bundle",
                    "description": "Corrugated shipping boxes, bundle of 25",
                    "price": "$39.99",
                }
            ],
            "Sharpie Industrial Extra Tough Permanent Markers, Black, 4/Pack": [
                {
                    "id": "MARKERS-SHARPIE-01",
                    "name": "Sharpie Industrial Extra Tough Permanent Markers, Black, 4/Pack",
                    "description": "Industrial permanent markers, 4-pack",
                    "price": "$9.49",
                }
            ],
        }

        # Direct match first
        if ingredient in mock_products:
            return mock_products[ingredient]

        # Fallback: case-insensitive partial matching
        for key, products in mock_products.items():
            if key.lower() in ingredient.lower() or ingredient.lower() in key.lower():
                return products

        return []


def get_agent_card(host: str, port: int) -> AgentCard:
    """Create agent card for the ingredient matcher"""
    import os

    skill = AgentSkill(
        id="match_ingredients",
        name="Ingredient Matching",
        description="Matches recipe ingredients to product catalog IDs",
        tags=["ingredients", "products", "matching"],
        examples=[
            "Match these ingredients: tomatoes, onions, garlic",
            "Find product IDs for: chicken, bread, milk",
        ],
    )

    # Use Kubernetes service name if available, otherwise fall back to host:port
    service_name = os.environ.get("SERVICE_NAME", "ingredientmatcheragent")
    service_port = os.environ.get("SERVICE_PORT", "8080")
    agent_url = f"http://{service_name}:{service_port}/"

    print(f"[SEARCH] [INGREDIENT_MATCHER] Agent card URL: {agent_url}")

    return AgentCard(
        name="Ingredient Matcher Agent",
        description="Matches recipe ingredients to product catalog entries using A2A protocol",
        url=agent_url,
        version="1.0.0",
        default_input_modes=["text"],
        default_output_modes=["text"],
        capabilities=AgentCapabilities(
            input_modes=["text"], output_modes=["text"], streaming=False
        ),
        skills=[skill],
    )


def main():
    """Main function to start the Ingredient Matcher Agent server"""
    host = "0.0.0.0"
    port = 8080

    logger.info(f"Starting Ingredient Matcher Agent on {host}:{port}")

    # Create agent card
    agent_card = get_agent_card(host, port)

    # Create task store
    task_store = InMemoryTaskStore()

    # Create agent executor
    agent_executor = IngredientMatcherExecutor()

    # Create request handler
    request_handler = DefaultRequestHandler(
        agent_executor=agent_executor,
        task_store=task_store,
    )

    # Create A2A server application
    server = A2AStarletteApplication(
        agent_card=agent_card, http_handler=request_handler
    )

    # Build and run the server
    app = server.build()
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    main()
