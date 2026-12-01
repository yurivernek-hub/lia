import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import user_settings as settings


class SettingsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        for key, value in {
            'PRIVATE_DIR': self.folder,
            'SETTINGS_FILE': self.folder / 'settings.json',
            'MEMORY_FILE': self.folder / 'memories.json',
            'PROFILE_FILE': self.folder / 'profile.json',
        }.items():
            active = patch.object(settings, key, value)
            active.start()
            self.addCleanup(active.stop)

    def test_save_preserves_unrelated_settings_and_private_mode(self):
        initial = settings.initialize_settings()
        initial['weather_city'] = 'Example City'
        settings.write_private_json(settings.SETTINGS_FILE, initial)
        settings.save_settings({'agent_name': 'Aurora', 'memory_mode': 'ask', 'detail_level': '90'})
        loaded = settings.initialize_settings()
        self.assertEqual(loaded['weather_city'], 'Example City')
        self.assertEqual(loaded['agent_name'], 'Aurora')
        self.assertEqual(loaded['memory_mode'], 'ask')
        self.assertEqual(settings.SETTINGS_FILE.stat().st_mode & 0o777, 0o600)

    def test_invalid_update_does_not_change_file(self):
        settings.initialize_settings()
        original = settings.SETTINGS_FILE.read_bytes()
        for changes in ({'memory_mode': 'invalid'}, {'detail_level': '101'}, {'name': []}, {'unknown': 'x'}):
            with self.assertRaises(ValueError):
                settings.save_settings(changes)
            self.assertEqual(settings.SETTINGS_FILE.read_bytes(), original)

    def test_upgrade_preserves_existing_values(self):
        settings.write_private_json(settings.SETTINGS_FILE, {'name': 'Example', 'memory_mode': 'manual'})
        loaded = settings.initialize_settings()
        self.assertEqual(loaded['name'], 'Example')
        self.assertEqual(loaded['memory_mode'], 'manual')
        self.assertEqual(loaded['agent_name'], 'Lia')

    def test_style_uses_selected_values(self):
        text = settings.personality_instruction({'tone': 'Formal', 'humor_level': '0', 'detail_level': '90'})
        self.assertIn('Tone: Formal', text)
        self.assertIn('humor: 0', text)
        self.assertIn('detail: 90', text)
