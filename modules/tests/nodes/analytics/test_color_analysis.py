# region Test Color Analysis Node
from modules.nodes.analytics.color_analysis import LF_ColorAnalysis, NODE_CLASS_MAPPINGS, NODE_DISPLAY_NAME_MAPPINGS

import unittest
import numpy as np
import pytest
import torch

from modules.tests.page import heard  # noqa: F401 (fixture)
from modules.tests.run_node import run_node
from modules.utils.constants import Input


class TestColorAnalysisNode(unittest.TestCase):
    """Test cases for LF_ColorAnalysis node following TDD principles."""

    @pytest.fixture(autouse=True)
    def _page(self, heard):
        self.heard = heard

    def setUp(self):
        """Set up test fixtures."""
        self.test_node_id = "test_node_123"

    def test_class_attributes(self):
        """Test class attributes are properly set."""
        self.assertEqual(LF_ColorAnalysis.CATEGORY, "✨ LF Nodes/Analytics")
        self.assertEqual(tuple(LF_ColorAnalysis.OUTPUT_IS_LIST), (False, True, False))
        self.assertEqual(tuple(LF_ColorAnalysis.RETURN_TYPES), (Input.IMAGE, Input.IMAGE, Input.JSON))
        self.assertEqual(tuple(LF_ColorAnalysis.RETURN_NAMES), ("image", "image_list", "dataset"))
        self.assertTrue(LF_ColorAnalysis.OUTPUT_NODE)

    def test_input_types_structure(self):
        """Test INPUT_TYPES returns correct structure."""
        inputs = LF_ColorAnalysis.INPUT_TYPES()

        # Check required inputs
        self.assertIn("required", inputs)
        self.assertIn("source_image", inputs["required"])
        self.assertIn("target_image", inputs["required"])

        # Check optional inputs
        self.assertIn("optional", inputs)
        self.assertIn("ui_widget", inputs["optional"])

        # Check hidden inputs
        self.assertIn("hidden", inputs)
        self.assertIn("unique_id", inputs["hidden"])

    def test_input_types_validation(self):
        """Test INPUT_TYPES parameter validation."""
        inputs = LF_ColorAnalysis.INPUT_TYPES()

        # Check source_image input
        source_input = inputs["required"]["source_image"]
        self.assertEqual(source_input[0], Input.IMAGE)
        self.assertIn("tooltip", source_input[1])

        # Check target_image input
        target_input = inputs["required"]["target_image"]
        self.assertEqual(target_input[0], Input.IMAGE)
        self.assertIn("tooltip", target_input[1])

        # Check ui_widget input
        ui_widget_input = inputs["optional"]["ui_widget"]
        self.assertEqual(ui_widget_input[0], Input.LF_TAB_BAR_CHART)
        self.assertEqual(ui_widget_input[1]["default"], {})

    def test_node_mappings(self):
        """Test node class and display name mappings."""
        self.assertIn("LF_ColorAnalysis", NODE_CLASS_MAPPINGS)
        self.assertEqual(NODE_CLASS_MAPPINGS["LF_ColorAnalysis"], LF_ColorAnalysis)
        self.assertIn("LF_ColorAnalysis", NODE_DISPLAY_NAME_MAPPINGS)
        self.assertEqual(NODE_DISPLAY_NAME_MAPPINGS["LF_ColorAnalysis"], "Color Analysis")

    def test_execute_successful_processing(self):
        """Test successful color analysis processing."""
        # Create test images (simple 2x2 RGB images)
        source_image = torch.tensor([[[[255, 0, 0], [0, 255, 0]],
                                      [[0, 0, 255], [255, 255, 255]]]], dtype=torch.float32)  # 1x2x2x3

        target_image = torch.tensor([[[[100, 50, 25], [25, 100, 50]],
                                      [[50, 25, 100], [200, 150, 100]]]], dtype=torch.float32)  # 1x2x2x3

        # Execute the node
        result = run_node(LF_ColorAnalysis, source_image=source_image, target_image=target_image,
                          node_id=self.test_node_id)

        # Verify results
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 3)

        # Check image outputs
        image_batch, image_list, dataset = result
        self.assertIsNotNone(image_batch)
        self.assertIsInstance(image_list, list)
        self.assertIsInstance(dataset, dict)

        # Verify the page was sent the datasets
        (event, payload), = self.heard
        self.assertEqual(event, "lf-coloranalysis")
        self.assertIn("datasets", payload)
        self.assertEqual(payload["node"], self.test_node_id)

    def test_execute_batch_processing(self):
        """Test color analysis with multiple image pairs."""
        # Create test images (batch of 2 images each)
        source_images = [
            torch.tensor([[[[255, 0, 0], [0, 255, 0]], [[0, 0, 255], [255, 255, 255]]]], dtype=torch.float32),
            torch.tensor([[[[100, 100, 100], [50, 50, 50]], [[150, 150, 150], [200, 200, 200]]]], dtype=torch.float32)
        ]

        target_images = [
            torch.tensor([[[[100, 50, 25], [25, 100, 50]], [[50, 25, 100], [200, 150, 100]]]], dtype=torch.float32),
            torch.tensor([[[[75, 125, 175], [25, 75, 125]], [[125, 175, 225], [150, 100, 50]]]], dtype=torch.float32)
        ]

        # Execute the node
        result = run_node(LF_ColorAnalysis, source_image=source_images, target_image=target_images,
                          node_id=self.test_node_id)

        # Verify results
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 3)

        image_batch, image_list, dataset = result
        self.assertIsNotNone(image_batch)
        self.assertIsInstance(image_list, list)
        self.assertIsInstance(dataset, dict)

        # Should have datasets for both images
        self.assertIn("Image #1", dataset)
        self.assertIn("Image #2", dataset)

    def test_execute_mismatched_batch_sizes(self):
        """Test execute raises error for mismatched batch sizes."""
        # Create images with different batch sizes that will result in different normalized lengths
        source_image = torch.tensor([[[[255, 0, 0], [0, 255, 0]],
                                      [[0, 0, 255], [255, 255, 255]]]], dtype=torch.float32)  # 1 image

        target_images = [
            torch.tensor([[[[100, 50, 25], [25, 100, 50]], [[50, 25, 100], [200, 150, 100]]]], dtype=torch.float32),  # 1 image
            torch.tensor([[[[75, 125, 175], [25, 75, 125]], [[125, 175, 225], [150, 100, 50]]]], dtype=torch.float32)   # 1 image
        ]  # 2 images total

        with self.assertRaises(ValueError) as context:
            run_node(LF_ColorAnalysis, source_image=source_image, target_image=target_images,
                     node_id=self.test_node_id)

        self.assertIn("Source and Target batches should have the same number of images", str(context.exception))

    def test_execute_empty_images(self):
        """Test execute with empty image inputs."""
        with self.assertRaises(ValueError):
            run_node(LF_ColorAnalysis, source_image=None, target_image=None, node_id=self.test_node_id)

    def test_execute_with_ui_widget(self):
        """Test execute with ui_widget parameter."""
        # Create test images
        source_image = torch.tensor([[[[255, 0, 0], [0, 255, 0]],
                                      [[0, 0, 255], [255, 255, 255]]]], dtype=torch.float32)

        target_image = torch.tensor([[[[100, 50, 25], [25, 100, 50]],
                                      [[50, 25, 100], [200, 150, 100]]]], dtype=torch.float32)

        ui_widget = {"some": "config"}

        # Execute the node
        result = run_node(LF_ColorAnalysis, source_image=source_image, target_image=target_image, ui_widget=ui_widget,
                          node_id=self.test_node_id)

        # Verify results
        self.assertIsInstance(result, tuple)
        self.assertEqual(len(result), 3)

    def test_generate_mapping_basic(self):
        """Test generate_mapping with basic histograms."""
        # Create simple histograms (256 values for 0-255 intensity levels)
        source_hist = np.zeros(256, dtype=int)
        source_hist[3:6] = 1  # Peak at intensity 3-5

        target_hist = np.zeros(256, dtype=int)
        target_hist[2:5] = 1  # Peak at intensity 2-4

        mapping = LF_ColorAnalysis.generate_mapping(target_hist, source_hist)

        # Verify mapping is a list of length 256
        self.assertIsInstance(mapping, list)
        self.assertEqual(len(mapping), 256)

        # Verify all values are integers between 0-255
        for value in mapping:
            self.assertIsInstance(value, int)
            self.assertGreaterEqual(value, 0)
            self.assertLessEqual(value, 255)

    def test_generate_mapping_identical_histograms(self):
        """Test generate_mapping with identical histograms."""
        # Create identical histograms
        hist = np.zeros(256, dtype=int)
        hist[3:6] = 1

        mapping = LF_ColorAnalysis.generate_mapping(hist, hist)

        # For identical histograms, mapping should be identity (0->0, 1->1, etc.)
        for i in range(256):
            if i < len(hist) and hist[i] > 0:
                # Values should map to themselves for the range of the histogram
                self.assertEqual(mapping[i], i)
            else:
                # Values beyond histogram range should still be valid
                self.assertIsInstance(mapping[i], int)

    def test_generate_mapping_edge_cases(self):
        """Test generate_mapping with edge case histograms."""
        # Test with uniform distribution
        uniform_hist = np.ones(256, dtype=int)
        mapping = LF_ColorAnalysis.generate_mapping(uniform_hist, uniform_hist)

        self.assertIsInstance(mapping, list)
        self.assertEqual(len(mapping), 256)

        # Test with single peak
        peak_hist = np.zeros(256, dtype=int)
        peak_hist[128] = 100
        mapping = LF_ColorAnalysis.generate_mapping(peak_hist, peak_hist)

        self.assertIsInstance(mapping, list)
        self.assertEqual(len(mapping), 256)


if __name__ == '__main__':
    unittest.main()
# endregion
