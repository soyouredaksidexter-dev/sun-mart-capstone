"""Konfigurasi aplikasi.

Semua asumsi tim (stok minus tetap diproses, jendela forecasting, ambang prioritas)
sengaja dijadikan konfigurasi agar bisa diubah lewat environment variable.
"""

from functools import lru_cache

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Infrastruktur
    database_url: str = "postgresql+psycopg://sunmart:sunmart@localhost:5432/sunmart"
    cors_origins: str = "http://localhost:5173"

    # Auth
    jwt_secret: str = "ganti-dengan-secret-acak"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480
    # Kunci rahasia untuk service AE yang memanggil /api/ml/* tanpa login.
    # Kosong = akses lewat X-API-Key dimatikan (hanya token login yang berlaku).
    ml_api_key: str = ""
    # API model milik tim AE (forecast + restock + chatbot). Kosong = fitur AI nonaktif.
    ae_api_url: str = ""
    ae_api_key: str = ""
    ae_timeout_seconds: float = 60.0

    # ASUMSI TIM (bisa diubah)
    allow_negative_stock: bool = True  # penjualan yang membuat stok minus tetap diproses
    forecast_window_days: int = 28  # N hari untuk rata-rata penjualan harian
    priority_critical_days: float = 3  # sisa_hari <= ini -> Kritis
    priority_soon_days: float = 7  # sisa_hari <= ini -> Segera restock
    restock_cover_days: int = 14  # usulan beli menutup kebutuhan N hari

    @field_validator("database_url")
    @classmethod
    def _driver(cls, v: str) -> str:
        """Terima URL dari Neon/Vercel apa adanya (postgres:// atau postgresql://)."""
        for prefix in ("postgres://", "postgresql://"):
            if v.startswith(prefix):
                return "postgresql+psycopg://" + v[len(prefix):]
        return v

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


@lru_cache
def get_settings() -> Settings:
    return Settings()
