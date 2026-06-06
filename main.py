from fastapi import FastAPI, Request, UploadFile, File, HTTPException
from fastapi.responses import HTMLResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
import rasterio
from rasterio.warp import transform_bounds
import numpy as np
from PIL import Image
from io import BytesIO
import os
from pathlib import Path
import uuid

app = FastAPI(title="GeoAid Responder MVP")

app.mount("/static", StaticFiles(directory="static"), name="static")
templates = Jinja2Templates(directory="templates")

UPLOAD_DIR = Path("uploads")
UPLOAD_DIR.mkdir(exist_ok=True)

@app.get("/", response_class=HTMLResponse)
async def read_root(request: Request):
    return templates.TemplateResponse(request, "index.html")

@app.post("/analyze")
async def analyze_aoi(payload: dict):
    geojson_data = payload.get("geojson", {})
    features = geojson_data.get("features", [])
    return {
        "status": "success",
        "insights": {
            "aoi_area_estimate": "4.2 hectares",
            "damage_risk_level": "HIGH",
            "annotations_processed": len(features),
            "recommendation": "Immediate field inspection recommended for the marked zones based on spectral anomaly simulation."
        }
    }

@app.post("/upload-geotiff")
async def upload_geotiff(file: UploadFile = File(...)):
    if not file.filename.lower().endswith(('.tif', '.tiff')):
        raise HTTPException(status_code=400, detail="File must be a GeoTIFF (.tif/.tiff)")
    
    file_id = str(uuid.uuid4())
    file_path = UPLOAD_DIR / f"{file_id}.tif"
    
    with open(file_path, "wb") as buffer:
        buffer.write(await file.read())
    
    try:
        with rasterio.open(file_path) as src:
            metadata = {
                "file_id": file_id,
                "filename": file.filename,
                "width": src.width,
                "height": src.height,
                "crs": str(src.crs),
                "count": src.count
            }
    except Exception as e:
        os.remove(file_path)
        raise HTTPException(status_code=400, detail=f"Invalid GeoTIFF: {str(e)}")
    
    return metadata

@app.get("/geotiff/{file_id}/bounds")
async def get_geotiff_bounds(file_id: str):
    file_path = UPLOAD_DIR / f"{file_id}.tif"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")

    try:
        with rasterio.open(file_path) as src:
            bounds = src.bounds
            if src.crs and src.crs.to_epsg() != 4326:
                left, bottom, right, top = transform_bounds(src.crs, "EPSG:4326", *bounds)
                return {"north": top, "south": bottom, "east": right, "west": left}
            else:
                return {"north": bounds.top, "south": bounds.bottom, "east": bounds.right, "west": bounds.left}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error reading bounds: {str(e)}")

@app.get("/geotiff/{file_id}/overlay")
async def get_geotiff_overlay(file_id: str):
    file_path = UPLOAD_DIR / f"{file_id}.tif"
    if not file_path.exists():
        raise HTTPException(status_code=404, detail="File not found")
    
    try:
        with rasterio.open(file_path) as src:
            if src.count >= 3:
                data = src.read([1, 2, 3])  
                data = np.transpose(data, (1, 2, 0))
                
                if data.dtype != np.uint8:
                    data = ((data - data.min()) / (data.max() - data.min()) * 255).astype(np.uint8)
                
                img = Image.fromarray(data)
                img_bytes = BytesIO()
                img.save(img_bytes, format='PNG')
                img_bytes.seek(0)
                
                return Response(content=img_bytes.getvalue(), media_type="image/png")
            else:
                raise HTTPException(status_code=400, detail="GeoTIFF must have at least 3 bands for RGB display")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Error processing GeoTIFF: {str(e)}")