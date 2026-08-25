import json
import os
from typing import List, Dict, Optional
import recipe_pb2


class RecipeStore:
    """Simple JSON-based recipe/kit datastore for StapleStack"""

    def __init__(self, data_file: str = "data/recipes.json"):
        self.data_file = data_file
        # Check relative and absolute paths for flexibility
        if not os.path.exists(self.data_file):
            alt_path = os.path.join(os.path.dirname(__file__), "data", "recipes.json")
            if os.path.exists(alt_path):
                self.data_file = alt_path
        self.recipes = self._load_recipes()

    def _load_recipes(self) -> List[Dict]:
        """Load recipes from JSON file"""
        try:
            with open(self.data_file, "r") as f:
                data = json.load(f)
                return data.get("recipes", [])
        except FileNotFoundError:
            print(f"Recipe data file {self.data_file} not found")
            return []
        except json.JSONDecodeError:
            print(f"Invalid JSON in {self.data_file}")
            return []

    def list_recipes(self, account_type: Optional[str] = None) -> recipe_pb2.ListRecipesResponse:
        """Return all recipes as gRPC response, prioritizing the requested account_type"""
        recipes = []
        all_recipe_data = self.recipes.copy()

        # If an account_type is specified, sort matching recipes first
        if account_type:
            all_recipe_data.sort(
                key=lambda r: 0 if r.get("account_type", "").lower() == account_type.lower() else 1
            )

        for recipe_data in all_recipe_data:
            ingredients = []
            for ing in recipe_data.get("ingredients", []):
                ingredient = recipe_pb2.Ingredient(
                    name=ing["name"],
                    quantity=float(ing["quantity"]),
                    unit=ing.get("unit", "units"),
                )
                ingredients.append(ingredient)

            recipe = recipe_pb2.Recipe(
                recipe_id=recipe_data["recipe_id"],
                title=recipe_data["title"],
                description=recipe_data.get("description", ""),
                default_servings=int(recipe_data.get("default_servings", 1)),
                cook_time=recipe_data.get("cook_time", ""),
                ingredients=ingredients,
                instructions=recipe_data.get("instructions", []),
            )
            recipes.append(recipe)

        return recipe_pb2.ListRecipesResponse(recipes=recipes)

    def get_recipe(self, recipe_id: str) -> Optional[recipe_pb2.Recipe]:
        """Get a specific recipe by ID"""
        for recipe_data in self.recipes:
            if recipe_data["recipe_id"] == recipe_id:
                ingredients = []
                for ing in recipe_data.get("ingredients", []):
                    ingredient = recipe_pb2.Ingredient(
                        name=ing["name"],
                        quantity=float(ing["quantity"]),
                        unit=ing.get("unit", "units"),
                    )
                    ingredients.append(ingredient)

                return recipe_pb2.Recipe(
                    recipe_id=recipe_data["recipe_id"],
                    title=recipe_data["title"],
                    description=recipe_data.get("description", ""),
                    default_servings=int(recipe_data.get("default_servings", 1)),
                    cook_time=recipe_data.get("cook_time", ""),
                    ingredients=ingredients,
                    instructions=recipe_data.get("instructions", []),
                )
        return None

    def scale_ingredients(
        self,
        recipe: recipe_pb2.Recipe,
        target_servings: int,
        excluded_ingredients: Optional[List[str]] = None,
    ) -> List[str]:
        """Scale recipe supplies for target servings/crew size and filter out excluded items"""
        if target_servings <= 0:
            target_servings = recipe.default_servings if recipe.default_servings > 0 else 1

        scale_factor = target_servings / (recipe.default_servings if recipe.default_servings > 0 else 1)
        scaled_ingredients = []
        excluded_set = set(e.strip().lower() for e in (excluded_ingredients or []))

        for ingredient in recipe.ingredients:
            # Check if this ingredient was excluded / unchecked by the user
            ing_name_lower = ingredient.name.strip().lower()
            if any(exc in ing_name_lower or ing_name_lower in exc for exc in excluded_set if exc):
                print(f"[OMIT] Omitting excluded item: {ingredient.name}")
                continue

            scaled_quantity = max(1.0, ingredient.quantity * scale_factor)
            unit = ingredient.unit or "units"

            # Format nicely for countable or pack items
            if unit in ["unit", "units", "box", "boxes", "case", "cases", "pack", "packs", "bundle", "bundles", "bag", "bags", "roll", "rolls", "jug", "jugs", "canister", "bottle", "bottles"]:
                qty = int(round(scaled_quantity))
                scaled_text = f"{qty} {unit} {ingredient.name}"
            else:
                if scaled_quantity == int(scaled_quantity):
                    scaled_text = f"{int(scaled_quantity)} {unit} {ingredient.name}"
                else:
                    scaled_text = f"{scaled_quantity:.1f} {unit} {ingredient.name}"

            scaled_ingredients.append(scaled_text)

        return scaled_ingredients
