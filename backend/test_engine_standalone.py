"""Test script to verify ProcessingEngineImpl works with synthetic data."""
import sys
sys.path.insert(0, '.')

from app.core.config import Settings
from app.satellite.engine import ProcessingEngineImpl
from app.core.models import Base
from sqlalchemy import create_engine
from sqlalchemy.orm import Session
from app.storage.service import StorageService
from app.storage.config import StorageConfig
from app.satellite.retrieval import SatelliteRetrievalService
from app.storage.downloads import DownloadManager

# Create settings
settings = Settings(
    app_name='test',
    environment='test',
    database_url='sqlite:///test.db',
    token_secret='test',
    token_ttl_minutes=60,
    cors_origins=('http://testserver',),
    seed_demo_data=True,
    demo_password='test',
    demo_auto_login=True,
    storage_root='E:/temp/test-storage',
    satellite_provider='copernicus_cdse',
    satellite_client_id='test',
    satellite_client_secret='test',
    satellite_token_url='https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token',
    satellite_cdse_odata_url='https://catalogue.dataspace.copernicus.eu/odata/v1/Products',
    satellite_cdse_download_timeout_seconds=600,
    satellite_cdse_chunk_size=1024*1024,
    satellite_cdse_max_retries=3,
    satellite_timeout_seconds=20,
    satellite_catalog_url='https://sh.dataspace.copernicus.eu/catalog/v1/search',
)

print('Settings created successfully')

# Create engine
engine = create_engine('sqlite:///:memory:')
Base.metadata.create_all(engine)
session = Session(engine)

# Create storage
storage_config = StorageConfig.from_settings(settings)
storage = StorageService(storage_config)
downloads = DownloadManager(max_concurrent=1)

# Try to create engine
from app.satellite.engine import ProcessingEngineImpl
from app.satellite.retrieval import SatelliteRetrievalService

engine_impl = ProcessingEngineImpl(
    session=session,
    settings=Settings(
        app_name='test',
        environment='test',
        database_url='sqlite:///:memory:',
        token_secret='test',
        token_ttl_minutes=60,
        cors_origins=('http://testserver',),
        seed_demo_data=True,
        demo_password='test',
        demo_auto_login=True,
        storage_root='E:/temp/test-storage',
        satellite_provider='copernicus_cdse',
        satellite_client_id='test',
        satellite_client_secret='test',
        satellite_token_url='https://identity.dataspace.copernicus.eu/auth/realms/CDSE/protocol/openid-connect/token',
        satellite_cdse_odata_url='https://catalogue.dataspace.copernicus.eu/odata/v1/Products',
        satellite_cdse_download_timeout_seconds=600,
        satellite_cdse_chunk_size=1024*1024,
        satellite_cdse_max_retries=3,
        satellite_timeout_seconds=20,
        satellite_catalog_url='https://sh.dataspace.copernicus.eu/catalog/v1/search',
    ),
    storage=StorageService(StorageConfig.from_settings(settings)),
    retrieval=SatelliteRetrievalService(
        session=session,
        settings=settings,
        storage=StorageService(StorageConfig.from_settings(settings)),
        downloads=DownloadManager(max_concurrent=1),
        transport=None,
    ),
    download_transport=None,
)

print('Engine created successfully')
print('Engine type:', type(engine_impl))

# Check if methods exist
methods = [m for m in dir(engine_impl) if not m.startswith('_')]
print('Methods:', methods)
print('SUCCESS: Engine created successfully')