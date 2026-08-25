# gRPC Server for RecipeService (StapleStack Cart-to-Complete)
# Bridges gRPC requests to StapleStack kit processing logic

import os
import grpc
from concurrent import futures
import recipe_pb2, recipe_pb2_grpc
from recipe_store import RecipeStore
from multi_tool_agent.recipe_generator import RecipeGenerator


class RecipeServiceImpl(recipe_pb2_grpc.RecipeServiceServicer):
    def __init__(self):
        self.recipe_store = RecipeStore()
        self.recipe_generator = RecipeGenerator()

    def _optimize_and_encode_image(self, image_file_path: str) -> str:
        """
        Memory-efficient image optimization and base64 encoding
        """
        import base64
        try:
            from PIL import Image
            import io
            with Image.open(image_file_path) as img:
                max_size = (384, 384)
                img.thumbnail(max_size, Image.Resampling.LANCZOS)
                if img.mode in ("RGBA", "LA", "P"):
                    img = img.convert("RGB")
                buffer = io.BytesIO()
                img.save(buffer, format='JPEG', quality=75, optimize=True)
                buffer.seek(0)
                image_data_b64 = base64.b64encode(buffer.getvalue()).decode("utf-8")
                return image_data_b64
        except Exception as e:
            try:
                with open(image_file_path, "rb") as img_file:
                    return base64.b64encode(img_file.read()).decode("utf-8")
            except Exception:
                return ""

    def AddRecipe(self, request, context):
        """Handle gRPC AddRecipe requests by forwarding to ADK agent"""
        try:
            from multi_tool_agent.agent import process_recipe
            result = process_recipe(request.recipe_text, request.user_id)
            if result["status"] == "success":
                return recipe_pb2.AddRecipeResponse(
                    success=True,
                    message=result["message"],
                )
            else:
                return recipe_pb2.AddRecipeResponse(
                    success=False,
                    message=result.get("error_message", "Error processing recipe"),
                )
        except Exception as e:
            return recipe_pb2.AddRecipeResponse(
                success=False, message=f"Error processing recipe: {str(e)}"
            )

    def ListRecipes(self, request, context):
        """Return list of available StapleStack kits"""
        try:
            account_type = getattr(request, 'account_type', None)
            return self.recipe_store.list_recipes(account_type=account_type)
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Error listing recipes: {str(e)}")
            return recipe_pb2.ListRecipesResponse()

    def GetRecipe(self, request, context):
        """Get a specific StapleStack kit by ID"""
        try:
            recipe = self.recipe_store.get_recipe(request.recipe_id)
            if recipe:
                return recipe_pb2.GetRecipeResponse(recipe=recipe)
            else:
                context.set_code(grpc.StatusCode.NOT_FOUND)
                context.set_details(f"Recipe {request.recipe_id} not found")
                return recipe_pb2.GetRecipeResponse()
        except Exception as e:
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Error getting recipe: {str(e)}")
            return recipe_pb2.GetRecipeResponse()

    def GetSuggestedRecipes(self, request, context):
        """Generate personalized StapleStack kit suggestions based on cart contents and account persona"""
        try:
            cart_items = list(request.cart_items)
            account_type = getattr(request, 'account_type', 'individual') or 'individual'
            session_id = request.session_id or ""
            print(f"[KIT] Generating StapleStack kit for cart items: {cart_items} (Account: {account_type})")

            suggested_recipes = self.recipe_generator.generate_suggested_recipes(
                cart_items=cart_items,
                session_id=session_id,
                account_type=account_type,
            )

            proto_recipes = []
            for recipe_data in suggested_recipes:
                proto_ingredients = []
                for ing in recipe_data.get("ingredients", []):
                    proto_ingredients.append(recipe_pb2.Ingredient(
                        name=ing["name"],
                        quantity=float(ing["quantity"]),
                        unit=ing.get("unit", "units")
                    ))

                image_data_b64 = ""
                image_file_path = recipe_data.get("image_data", "")
                if image_file_path and os.path.exists(image_file_path):
                    image_data_b64 = self._optimize_and_encode_image(image_file_path)

                proto_recipe = recipe_pb2.Recipe(
                    recipe_id=recipe_data["recipe_id"],
                    title=recipe_data["title"],
                    description=recipe_data["description"],
                    default_servings=int(recipe_data.get("default_servings", 1)),
                    cook_time=recipe_data.get("cook_time", ""),
                    ingredients=proto_ingredients,
                    instructions=recipe_data.get("instructions", []),
                    image_data=image_data_b64,
                )
                proto_recipes.append(proto_recipe)

            print(f"[OK] Returning {len(proto_recipes)} suggested StapleStack kits")
            return recipe_pb2.ListRecipesResponse(recipes=proto_recipes)

        except Exception as e:
            print(f"[ERROR] Error generating suggested recipes: {e}")
            context.set_code(grpc.StatusCode.INTERNAL)
            context.set_details(f"Error generating suggested recipes: {str(e)}")
            return recipe_pb2.ListRecipesResponse()

    def ProcessRecipeRequest(self, request, context):
        """Process StapleStack kit request - supports structured recipes and item exclusions"""
        try:
            from multi_tool_agent.agent import process_recipe

            if request.recipe_id:
                recipe = self.recipe_store.get_recipe(request.recipe_id)
                if not recipe:
                    return recipe_pb2.ProcessRecipeResponse(
                        success=False, message=f"Recipe {request.recipe_id} not found"
                    )

                target_servings = request.servings or recipe.default_servings
                excluded_ingredients = list(getattr(request, 'excluded_ingredients', []))

                # Scale supplies and exclude unselected items
                scaled_ingredients = self.recipe_store.scale_ingredients(
                    recipe, target_servings, excluded_ingredients=excluded_ingredients
                )

                if not scaled_ingredients:
                    return recipe_pb2.ProcessRecipeResponse(
                        success=True,
                        message="All items were omitted from kit. No items added to cart.",
                        matched_products=[],
                        ingredients=[],
                    )

                ingredients_text = ", ".join(scaled_ingredients)
                recipe_text = f"StapleStack Kit: {recipe.title} (sizing: {target_servings}). Supplies: {ingredients_text}"

                result = process_recipe(recipe_text, request.user_id or "default_user")

                if result["status"] == "success":
                    return recipe_pb2.ProcessRecipeResponse(
                        success=True,
                        message=f"Successfully added complete kit '{recipe.title}' to cart",
                        matched_products=result.get("matched_products", []),
                        ingredients=result.get("ingredients", []),
                        unmatched_ingredients=result.get("unmatched_ingredients", []),
                    )
                else:
                    return recipe_pb2.ProcessRecipeResponse(
                        success=False,
                        message=result.get("error_message", "Unknown error adding kit"),
                    )
            else:
                result = process_recipe(
                    request.message, request.user_id or "default_user"
                )

                if result["status"] == "success":
                    return recipe_pb2.ProcessRecipeResponse(
                        success=True,
                        message=result["message"],
                        matched_products=result.get("matched_products", []),
                        ingredients=result.get("ingredients", []),
                        unmatched_ingredients=result.get("unmatched_ingredients", []),
                    )
                else:
                    return recipe_pb2.ProcessRecipeResponse(
                        success=False,
                        message=result.get("error_message", "Unknown error"),
                    )

        except Exception as e:
            return recipe_pb2.ProcessRecipeResponse(
                success=False, message=f"Error processing recipe: {str(e)}"
            )


def serve():
    """Start the gRPC server"""
    server = grpc.server(futures.ThreadPoolExecutor(max_workers=10))
    recipe_pb2_grpc.add_RecipeServiceServicer_to_server(RecipeServiceImpl(), server)
    server.add_insecure_port("[::]:50055")
    server.start()
    print("StapleStack RecipeService gRPC server started on port 50055")
    server.wait_for_termination()


if __name__ == "__main__":
    serve()
