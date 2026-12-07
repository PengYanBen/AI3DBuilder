"""
Phase 3 — Classification Taxonomy Tests

测试 ClassificationTaxonomy 的加载、验证和查询功能。
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "tools", "python"))

from classification_taxonomy import (
    ClassificationTaxonomy, TaxonomyError, TAXONOMY_VERSION
)


TAXONOMY_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "..", "..",
    "schemas", "classification_taxonomy_v1_data.json"
)


class TestTaxonomyLoading(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)

    def test_load_success(self):
        self.taxonomy.load()
        self.assertTrue(self.taxonomy.is_loaded())

    def test_load_file_not_found(self):
        t = ClassificationTaxonomy("nonexistent.json")
        with self.assertRaises(TaxonomyError):
            t.load()

    def test_version_matches(self):
        self.taxonomy.load()
        self.assertEqual(self.taxonomy.get_version(), TAXONOMY_VERSION)


class TestCategoryValidation(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()

    def test_valid_categories(self):
        for cat in ["architecture", "structural", "prop", "nature",
                     "vehicle", "character", "environment", "other"]:
            self.assertTrue(self.taxonomy.validate_category(cat),
                            f"Category '{cat}' should be valid")

    def test_invalid_category(self):
        for cat in ["spaceship", "building_part", "sidewalk", "interior",
                     "signage", "lighting", "vegetation", "road", ""]:
            self.assertFalse(self.taxonomy.validate_category(cat),
                             f"Category '{cat}' should be invalid")

    def test_unknown_is_valid_category(self):
        # 'other' contains 'unknown' subcategory, but 'unknown' is NOT a category
        # 'other' is the catch-all category
        self.assertTrue(self.taxonomy.validate_category("other"))

    def test_get_categories_returns_all(self):
        cats = self.taxonomy.get_categories()
        self.assertEqual(len(cats), 8)
        self.assertIn("architecture", cats)
        self.assertIn("other", cats)


class TestSubcategoryValidation(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()

    def test_valid_subcategories_for_architecture(self):
        subs = self.taxonomy.get_subcategories("architecture")
        for expected in ["wall", "floor", "roof", "door", "window", "stairs", "building"]:
            self.assertIn(expected, subs,
                         f"Subcategory '{expected}' should be valid for architecture")
        # 'unknown' should NOT be in architecture subcategories
        self.assertNotIn("unknown", subs,
                        "'unknown' should NOT be valid for architecture")

    def test_unknown_subcategory_only_for_other(self):
        # 'unknown' subcategory is ONLY valid for 'other' category
        self.assertTrue(self.taxonomy.validate_subcategory("other", "unknown"))
        # All other categories should NOT accept 'unknown'
        for cat in ["architecture", "structural", "prop", "nature",
                     "vehicle", "character", "environment"]:
            self.assertFalse(self.taxonomy.validate_subcategory(cat, "unknown"),
                           f"'unknown' should NOT be valid subcategory for '{cat}'")

    def test_invalid_subcategory(self):
        self.assertFalse(self.taxonomy.validate_subcategory("architecture", "spaceship"))
        self.assertFalse(self.taxonomy.validate_subcategory("prop", "wall"))

    def test_subcategory_for_invalid_category(self):
        self.assertFalse(self.taxonomy.validate_subcategory("spaceship", "wall"))


class TestRoleValidation(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()

    def test_valid_roles(self):
        for role in ["structural_wall_segment", "wall_corner", "door_module",
                     "window_module", "floor_module", "roof_module",
                     "road_segment", "road_intersection", "decoration", "none"]:
            self.assertTrue(self.taxonomy.validate_role(role),
                           f"Role '{role}' should be valid")

    def test_invalid_role(self):
        self.assertFalse(self.taxonomy.validate_role("spaceship_pilot"))
        self.assertFalse(self.taxonomy.validate_role(""))

    def test_role_for_category(self):
        # structural_wall_segment is applicable to architecture
        self.assertTrue(self.taxonomy.validate_role_for_category(
            "structural_wall_segment", "architecture"))
        # structural_wall_segment is NOT applicable to prop
        self.assertFalse(self.taxonomy.validate_role_for_category(
            "structural_wall_segment", "prop"))
        # none is applicable to all (empty applicable_categories)
        self.assertTrue(self.taxonomy.validate_role_for_category("none", "architecture"))
        self.assertTrue(self.taxonomy.validate_role_for_category("none", "prop"))

    def test_get_roles_for_category(self):
        arch_roles = self.taxonomy.get_roles_for_category("architecture")
        self.assertIn("structural_wall_segment", arch_roles)
        self.assertIn("wall_corner", arch_roles)
        self.assertIn("door_module", arch_roles)
        self.assertIn("none", arch_roles)  # none applies to all
        # road_segment should NOT be in architecture roles
        self.assertNotIn("road_segment", arch_roles)

        env_roles = self.taxonomy.get_roles_for_category("environment")
        self.assertIn("road_segment", env_roles)
        self.assertIn("road_intersection", env_roles)


class TestFacadeOrientation(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()

    def test_valid_orientations(self):
        for orient in ["unknown", "north", "south", "east", "west"]:
            self.assertTrue(self.taxonomy.validate_facade_orientation(orient),
                           f"Orientation '{orient}' should be valid")

    def test_invalid_orientation(self):
        for orient in ["up", "down", "northeast", "", "North"]:
            self.assertFalse(self.taxonomy.validate_facade_orientation(orient),
                            f"Orientation '{orient}' should be invalid")


class TestFullClassificationValidation(unittest.TestCase):

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()

    def test_valid_full_classification(self):
        ok, errors = self.taxonomy.validate_classification(
            category="architecture",
            subcategory="wall",
            role="structural_wall_segment",
            facade_orientation="north",
            tags=["brick", "load_bearing"]
        )
        self.assertTrue(ok, f"Expected valid classification, got errors: {errors}")

    def test_invalid_category_in_full_validation(self):
        ok, errors = self.taxonomy.validate_classification(
            category="spaceship",
            subcategory="unknown",
            role="none",
            facade_orientation="unknown"
        )
        self.assertFalse(ok)
        self.assertTrue(any("Invalid category" in e for e in errors))

    def test_invalid_subcategory_in_full_validation(self):
        ok, errors = self.taxonomy.validate_classification(
            category="architecture",
            subcategory="spaceship",
            role="none",
            facade_orientation="unknown"
        )
        self.assertFalse(ok)
        self.assertTrue(any("Invalid subcategory" in e for e in errors))

    def test_invalid_role_for_category(self):
        ok, errors = self.taxonomy.validate_classification(
            category="prop",
            subcategory="furniture",
            role="structural_wall_segment",  # not applicable to prop
            facade_orientation="unknown"
        )
        self.assertFalse(ok)
        self.assertTrue(any("not applicable" in e for e in errors))

    def test_invalid_facade_orientation(self):
        ok, errors = self.taxonomy.validate_classification(
            category="prop",
            subcategory="furniture",
            role="none",
            facade_orientation="northeast"
        )
        self.assertFalse(ok)
        self.assertTrue(any("Invalid facade_orientation" in e for e in errors))

    def test_default_classification(self):
        default = self.taxonomy.get_default_classification()
        self.assertEqual(default["category"], "other")
        self.assertEqual(default["subcategory"], "unknown")
        self.assertEqual(default["role"], "none")
        self.assertEqual(default["facade_orientation"], "unknown")
        self.assertEqual(default["confidence"], 0.0)
        self.assertEqual(default["provenance"], "unknown")
        self.assertTrue(default["needs_review"])
        self.assertEqual(default["tags"], [])
        self.assertEqual(default["evidence"], [])

        # Default should pass validation
        ok, errors = self.taxonomy.validate_classification(
            category=default["category"],
            subcategory=default["subcategory"],
            role=default["role"],
            facade_orientation=default["facade_orientation"],
            tags=default["tags"]
        )
        self.assertTrue(ok, f"Default classification should be valid, got: {errors}")


class TestCategorySubcategoryMapping(unittest.TestCase):
    """验证用户要求的初始分类体系完整性"""

    def setUp(self):
        self.taxonomy = ClassificationTaxonomy(TAXONOMY_PATH)
        self.taxonomy.load()

    def test_architecture_subcategories(self):
        subs = self.taxonomy.get_subcategories("architecture")
        for expected in ["wall", "floor", "roof", "door", "window", "stairs", "building"]:
            self.assertIn(expected, subs)

    def test_structural_subcategories(self):
        subs = self.taxonomy.get_subcategories("structural")
        for expected in ["column", "beam", "pillar", "foundation"]:
            self.assertIn(expected, subs)

    def test_prop_subcategories(self):
        subs = self.taxonomy.get_subcategories("prop")
        for expected in ["furniture", "street_furniture", "decoration"]:
            self.assertIn(expected, subs)

    def test_nature_subcategories(self):
        subs = self.taxonomy.get_subcategories("nature")
        for expected in ["tree", "rock", "plant", "terrain"]:
            self.assertIn(expected, subs)

    def test_vehicle_subcategories(self):
        subs = self.taxonomy.get_subcategories("vehicle")
        for expected in ["car", "truck", "aircraft"]:
            self.assertIn(expected, subs)

    def test_character_subcategories(self):
        subs = self.taxonomy.get_subcategories("character")
        for expected in ["human", "creature", "robot"]:
            self.assertIn(expected, subs)

    def test_environment_subcategories(self):
        subs = self.taxonomy.get_subcategories("environment")
        for expected in ["road", "water", "bridge", "landscape"]:
            self.assertIn(expected, subs)

    def test_other_subcategories(self):
        subs = self.taxonomy.get_subcategories("other")
        self.assertIn("unknown", subs)


if __name__ == "__main__":
    unittest.main()