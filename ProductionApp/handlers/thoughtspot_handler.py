import os
import time
import uuid
import requests
from datetime import datetime
from pyspark.sql import SparkSession, Row
from pyspark.sql.types import *
from typing import Optional, Dict, List

import config
from utils.logger import logger


def get_metadata_schema():
    return StructType([
        StructField("export_id", StringType(), True),
        StructField("session_id", StringType(), True),
        StructField("source", StringType(), True),
        StructField("dashboard_id", StringType(), True),
        StructField("dashboard_name", StringType(), True),
        StructField("workspace_id", StringType(), True),
        StructField("report_id", StringType(), True),
        StructField("export_format", StringType(), True),
        StructField("file_path", StringType(), True),
        StructField("filename", StringType(), True),
        StructField("file_size_bytes", LongType(), True),
        StructField("file_size_mb", DoubleType(), True),
        StructField("timestamp", TimestampType(), True),
        StructField("export_status", StringType(), True),
        StructField("export_duration_ms", IntegerType(), True),
        StructField("error", StringType(), True)
    ])


def generate_export_id():
    return str(uuid.uuid4())


def save_to_delta(result_dict: Dict, table_name: str = config.THOUGHTSPOT_METADATA_TABLE):
    try:
        spark = SparkSession.builder.getOrCreate()
        schema = get_metadata_schema()
        df = spark.createDataFrame([Row(**result_dict)], schema=schema)
        df.write.format("delta").mode("append").option("mergeSchema", "true").saveAsTable(table_name)
        logger.debug(f"Saved metadata to {table_name}", show_in_ui=False)
    except Exception as e:
        logger.error(f"Failed to save metadata to Delta", exception=e)
        raise


def authenticate_thoughtspot(
    base_url: str,
    username: str,
    password: str,
    secret_key: Optional[str] = None
) -> Optional[Dict]:

    try:
        logger.info("Authenticating with ThoughtSpot...")

        base_url = base_url.rstrip('/')

        if secret_key:
            logger.info("Using secret key authentication")
            auth_url = f"{base_url}/api/rest/2.0/auth/token/full"
            
            payload = {
                "username": username,
                "secret_key": secret_key
            }
            
            response = requests.post(auth_url, json=payload)
            response.raise_for_status()
            
            result = response.json()
            
            logger.success("ThoughtSpot authentication successful (token)")
            return {
                "token": result.get("token"),
                "auth_type": "token",
                "base_url": base_url
            }
        else:
            logger.info("Using password authentication")
            auth_url = f"{base_url}/api/rest/2.0/auth/session/login"
            
            payload = {
                "username": username,
                "password": password
            }
            
            response = requests.post(auth_url, json=payload)
            response.raise_for_status()

            logger.success("ThoughtSpot authentication successful (session)")
            return {
                "cookies": response.cookies,
                "auth_type": "session",
                "base_url": base_url
            }
        
    except Exception as e:
        logger.error(f"ThoughtSpot authentication failed", exception=e)
        return None


def get_liveboard_details(auth_info: Dict, liveboard_id: str) -> Optional[Dict]:

    try:
        base_url = auth_info['base_url']
        details_url = f"{base_url}/api/rest/2.0/metadata/liveboard/{liveboard_id}"
        
        headers = {}
        cookies = None
        
        if auth_info['auth_type'] == 'token':
            headers['Authorization'] = f"Bearer {auth_info['token']}"
        else:
            cookies = auth_info['cookies']
        
        response = requests.get(details_url, headers=headers, cookies=cookies)
        response.raise_for_status()
        
        return response.json()
        
    except Exception as e:
        logger.error(f"Error getting Liveboard details", exception=e, show_in_ui=False)
        return None


def export_thoughtspot_liveboard(
    liveboard_id: str,
    auth_info: Dict,
    session_id: str,
    dashboard_name: Optional[str] = None,
    export_format: str = "PDF",
    max_retries: int = 3
) -> Dict:

    start_time = time.time()
    export_id = generate_export_id()
    timestamp = datetime.now()
    
    logger.info(f"Starting ThoughtSpot export for Liveboard: {liveboard_id}")
    
    base_url = auth_info['base_url']

    if not dashboard_name:
        logger.info("Fetching Liveboard details...")
        liveboard_details = get_liveboard_details(auth_info, liveboard_id)
        dashboard_name = liveboard_details.get('name', liveboard_id) if liveboard_details else liveboard_id

    headers = {"Content-Type": "application/json"}
    cookies = None
    
    if auth_info['auth_type'] == 'token':
        headers['Authorization'] = f"Bearer {auth_info['token']}"
    else:
        cookies = auth_info['cookies']
    
    for attempt in range(max_retries):
        try:
            export_url = f"{base_url}/api/rest/2.0/report/liveboard"

            export_request = {
                "metadata_identifier": liveboard_id,
                "file_format": export_format
            }
            
            logger.info(f"Initiating export (attempt {attempt + 1}/{max_retries})...")

            response = requests.post(
                export_url, 
                json=export_request, 
                headers=headers, 
                cookies=cookies,
                timeout=120
            )
            response.raise_for_status()

            file_bytes = response.content
            
            if not file_bytes or len(file_bytes) == 0:
                raise Exception("Export returned empty file")
            
            logger.success("Export completed successfully")
            
            file_size_mb = len(file_bytes) / (1024 * 1024)

            ts = timestamp.strftime("%Y%m%d_%H%M%S")
            filename = f"{session_id}_thoughtspot_{liveboard_id}_{ts}.{export_format.lower()}"
            filepath = os.path.join(config.THOUGHTSPOT_EXPORT_PATH, filename)
            
            os.makedirs(config.THOUGHTSPOT_EXPORT_PATH, exist_ok=True)
            
            with open(filepath, "wb") as f:
                f.write(file_bytes)

            if export_format.upper() == "PDF":
                try:
                    import PyPDF2
                    with open(filepath, 'rb') as pdf_file:
                        pdf_reader = PyPDF2.PdfReader(pdf_file)
                        actual_page_count = len(pdf_reader.pages)
                        logger.info(f"PDF contains {actual_page_count} pages", show_in_ui=False)
                except Exception as e:
                    logger.warning(f"Could not verify PDF page count: {e}", show_in_ui=False)
            
            duration_ms = int((time.time() - start_time) * 1000)
            
            logger.success(f"Export successful: {filename} ({file_size_mb:.2f} MB)")
            
            result = {
                "export_id": export_id,
                "session_id": session_id,
                "source": "thoughtspot",
                "dashboard_id": liveboard_id,
                "dashboard_name": dashboard_name,
                "workspace_id": None, 
                "report_id": liveboard_id,
                "export_format": export_format,
                "file_path": filepath,
                "filename": filename,
                "file_size_bytes": len(file_bytes),
                "file_size_mb": round(file_size_mb, 2),
                "timestamp": timestamp,
                "export_status": "success",
                "export_duration_ms": duration_ms,
                "error": None
            }

            logger.info("Saving metadata to Delta table...")
            save_to_delta(result)
            logger.success("Metadata saved successfully")
            
            return result
            
        except Exception as e:
            error_msg = str(e)
            logger.warning(f"Attempt {attempt + 1} failed: {error_msg}")
            
            if attempt == max_retries - 1:
                logger.error(f"Export failed after {max_retries} attempts")
                
                result = {
                    "export_id": export_id,
                    "session_id": session_id,
                    "source": "thoughtspot",
                    "dashboard_id": liveboard_id,
                    "dashboard_name": dashboard_name,
                    "workspace_id": None,
                    "report_id": liveboard_id,
                    "export_format": export_format,
                    "file_path": None,
                    "filename": None,
                    "file_size_bytes": None,
                    "file_size_mb": None,
                    "timestamp": timestamp,
                    "export_status": "failed",
                    "export_duration_ms": int((time.time() - start_time) * 1000),
                    "error": error_msg
                }
                
                save_to_delta(result)
                return result
            
            time.sleep(2 ** attempt)


def export_from_url(
    base_url: str,
    liveboard_id: str,
    username: str,
    password: Optional[str] = None,
    secret_key: Optional[str] = None,
    session_id: str = None,
    dashboard_name: Optional[str] = None
) -> Dict:
    
    logger.info(f"Starting ThoughtSpot export workflow...")
    
    auth_info = authenticate_thoughtspot(
        base_url=base_url,
        username=username,
        password=password,
        secret_key=secret_key
    )
    
    if not auth_info:
        return {
            'export_status': 'failed',
            'error': 'Authentication failed'
        }

    result = export_thoughtspot_liveboard(
        liveboard_id=liveboard_id,
        auth_info=auth_info,
        session_id=session_id,
        dashboard_name=dashboard_name
    )
    
    return result


def parse_thoughtspot_url(url: str) -> Optional[str]:

    try:

        url = url.split('?')[0]

        parts = url.split('/')

        for i, part in enumerate(parts):
            if 'pinboard' in part.lower():

                if i + 1 < len(parts):
                    liveboard_id = parts[i + 1]
                    liveboard_id = liveboard_id.split('#')[0]
                    return liveboard_id
                elif i + 2 < len(parts) and parts[i + 1] == 'view':
                    liveboard_id = parts[i + 2]
                    liveboard_id = liveboard_id.split('#')[0]
                    return liveboard_id
        
        logger.warning("Could not parse Liveboard ID from URL")
        return None
        
    except Exception as e:
        logger.error(f"Error parsing ThoughtSpot URL", exception=e, show_in_ui=False)
        return None