from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi import UploadFile, File, HTTPException
from fastapi.responses import JSONResponse
import rasterio
from rasterio.warp import calculate_default_transform, reproject, Resampling
import os
from pathlib import Path
import uuid
from PIL import Image
import numpy as np
from io import BytesIO
from rasterio.warp import transform_bounds

app = FastAPI(title="GeoAid Responder")

# Mount static files (for future images/css) and templates
app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")


@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse(request, "index.html")

@app.post("/analyze")
async def analyze_aoi(payload: dict):
    """
    MVP Mock Analysis Endpoint.
    Receives GeoJSON from frontend, returns a simulated insight report.
    """
    geojson_data = payload.get("geojson", {})
    features = geojson_data.get("features", [])
    
    # Count how many annotations/markers the user drew
    annotation_count = len(features)
    
    # Simulated backend processing delay (optional, makes it feel like "work" is happening)
    # In the future, this is where rasterio reads the GeoTIFF within the AOI bounds.
    
    return {
        "status": "success",
        "insights": {
            "aoi_area_estimate": "4.2 hectares", # Mocked for MVP
            "damage_risk_level": "HIGH",
            "annotations_processed": annotation_count,
            "recommendation": "Immediate field inspection recommended for the marked zones based on spectral anomaly simulation."
        }
    }

# Create upload directory
UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

@app.post("/upload-geotiff")
async def upload_geotiff(file: UploadFile = File(...)):
    """
    Upload and validate a GeoTIFF file.
    Returns file metadata and a unique ID for tile serving.
    """
    if not file.filename.lower().endswith(('.tif', '.tiff')):
        raise HTTPException(status_code=400, detail="File must be a GeoTIFF (.tif/.tiff)")
    
    # Generate unique ID
    file_id = str(uuid.uuid4())
    file_path = UPLOAD_DIR / f"{file_id}.tif"
    
    # Save file
    with open(file_path, "wb") as buffer:
        buffer.write(await file.read())
    
    # Validate and extract metadata
    try:
        with rasterio.open(file_path) as src:
            metadata = {
                "file_id": file_id,
                "filename": file.filename,
                "width": src.width,
                "height": src.height,
                "crs": str(src.crs),
                "bounds": src.bounds._asdict(),
                "count": src.count,
                "dtype": src.dtypes[0]
            }
    except Exception as e:
        os.remove(file_path)
        raise HTTPException(status_code=400, detail=f"Invalid GeoTIFF: {str(e)}")
    
    return metadata

@app.get("/geotiff/{file_id}/bounds")
async def get_geotiff_bounds(file_id: str):
    """Get the bounding box of an uploaded GeoTIFF in Lat/Lon (EPSG:4326)"""
    file_path = UPLOAD_DIR / f"{file_id}.tif"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        with rasterio.open(file_path) as src:
            bounds = src.bounds
            # If it's not already in Lat/Lon, transform it
            if src.crs and src.crs.to_epsg() != 4326:
                # transform_bounds returns (left, bottom, right, top)
                left, bottom, right, top = transform_bounds(src.crs, "EPSG:4326", *bounds)
                return {"north": top, "south": bottom, "east": right, "west": left}
            else:
                return {"north": bounds.top, "south": bounds.bottom, "east": bounds.right, "west": bounds.left}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading bounds: {str(e)}")

@app.get("/geotiff/{file_id}/overlay")
async def get_geotiff_overlay(file_id: str):
    """Convert GeoTIFF to a PNG for display on Leaflet map"""
    file_path = UPLOAD_DIR / f"{file_id}.tif"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    
    try:
        with rasterio.open(file_path) as src:
            if src.count >= 3:
                # Read RGB bands
                data = src.read([1, 2, 3])  
                # Transpose to (height, width, channels)
                data = np.transpose(data, (1, 2, 0))
                
                # Normalize to 0-255 if needed
                if data.dtype != np.uint8:
                    data = ((data - data.min()) / (data.max() - data.min()) * 255).astype(np.uint8)
                
                # Convert to PIL Image
                img = Image.fromarray(data)
                
                # Save to bytes
                img_bytes = BytesIO()
                img.save(img_bytes, format='PNG')
                img_bytes.seek(0)
                
                return Response(content=img_bytes.getvalue(), media_type="image/png")
            else:
                raise HTTPException(status_code=400, detail="GeoTIFF must have at least 3 bands for RGB display")
                
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing GeoTIFF: {str(e)}")