"""Nastavení aplikace v JSON na flashce (žádný registr, žádné QSettings)."""

import json
import os

from . import portable

DEFAULT_FILE = os.path.join(portable.DEFAULT_CONFIG_DIR, "default_config.json")


class Settings:
    def __init__(self, path=None):
        self.path = path or portable.SETTINGS_FILE
        self.data = {}
        self._load()

    def _load(self):
        for path in (DEFAULT_FILE, self.path):
            try:
                with open(path, encoding="utf-8") as fh:
                    self.data.update(json.load(fh))
            except (OSError, ValueError):
                pass

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, key, value):
        self.data[key] = value

    def save(self):
        """Atomický zápis: nejdřív do dočasného souboru ve stejné složce."""
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(self.data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, self.path)

    def model_dir(self):
        """Složka s modelem (relativní cesta se bere vůči složce aplikace)."""
        path = self.get("model_dir", "model")
        return path if os.path.isabs(path) else os.path.join(portable.APP_DIR, path)
