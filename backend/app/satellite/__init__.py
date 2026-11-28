"""Satellite intelligence foundation.

This package owns AOI metadata, provider product discovery, acquisition
pairing, processing-job lifecycle, analysis provenance, asset download
transport, and Sentinel-2 L2A raster processing.
"""

from app.satellite.transport import (
    AssetSelection,
    AssetSelectionError,
    AssetUnavailableError,
    CdseDownloadTransport,
    HttpDownloadTransport,
    MockDownloadTransport,
    MpcDownloadTransport,
    TransportAuthenticationError,
    TransportError,
    TransportRateLimitedError,
    TransportTimeoutError,
    TransportUnavailableError,
    select_data_assets,
    _validate_storage_path,
)

from app.satellite.processing import (
    RASTERIO_AVAILABLE,
    Sentinel2Band,
    SENTINEL2_L2A_BAND_MAP,
    SpectralIndex,
    ChangeIndex,
    SCLClass,
    MaskType,
    ProcessingError,
    InvalidRasterError,
    MissingBandError,
    BandMismatchError,
    RasterMetadata,
    SpectralIndexResult,
    ChangeDetectionResult,
    MaskResult,
    ValidatedRaster,
    validate_sentinel2_l2a_raster,
    calculate_ndvi,
    calculate_ndwi,
    calculate_mndwi,
    calculate_spectral_index,
    compute_scl_masks,
    calculate_change_detection,
    write_spectral_index_geotiff,
    read_spectral_index_geotiff,
    write_change_detection_geotiff,
    read_change_detection_geotiff,
    OpticalWaterResult,
    calculate_optical_flood_water,
    discover_sentinel2_bands_from_path,
    # Sentinel-1 SAR
    Sentinel1Polarization,
    SarRasterMetadata,
    ValidatedSarRaster,
    SarWaterClassificationResult,
    SarChangeDetectionResult,
    validate_sentinel1_grd_raster,
    calibrate_sentinel1_backscatter,
    lee_speckle_filter,
    filter_sar_raster,
    classify_sar_flood_water,
    calculate_sar_change_detection,
    write_sar_geotiff,
    read_sar_geotiff,
    extract_flood_polygons_from_mask,
    parse_sentinel1_calibration_xml,
)

from app.satellite.engine import ProcessingEngineImpl, ProcessingEngineError
from app.satellite.jobs import (
    ProcessingEngine,
    ProcessingEngineError as JobsProcessingEngineError,
)
from app.satellite.transport import (
    AssetSelection,
    AssetSelectionError,
    AssetUnavailableError,
    CdseDownloadTransport,
    HttpDownloadTransport,
    MockDownloadTransport,
    MpcDownloadTransport,
    TransportAuthenticationError,
    TransportError,
    TransportRateLimitedError,
    TransportTimeoutError,
    TransportUnavailableError,
    select_data_assets,
    _validate_storage_path,
)
