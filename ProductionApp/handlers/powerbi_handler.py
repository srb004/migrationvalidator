import os
import time
import uuid
import requests
import msal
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


def parse_powerbi_url(url: str) -> Dict[str, Optional[str]]:
    parts = url.rstrip('/').split('/')
    
    result = {
        'workspace_id': None,
        'report_id': None,
        'dashboard_id': None
    }
    
    try:
        for i, part in enumerate(parts):
            if part == 'groups' and i + 1 < len(parts):
                result['workspace_id'] = parts[i + 1]
            if part == 'reports' and i + 1 < len(parts):
                result['report_id'] = parts[i + 1].split('?')[0]
            if part == 'dashboards' and i + 1 < len(parts):
                result['dashboard_id'] = parts[i + 1].split('?')[0]
    except Exception as e:
        logger.error(f"Error parsing URL", exception=e, show_in_ui=False)
    
    return result


def save_to_delta(result_dict: Dict, table_name: str = config.POWERBI_METADATA_TABLE):
    try:
        spark = SparkSession.builder.getOrCreate()
        schema = get_metadata_schema()
        df = spark.createDataFrame([Row(**result_dict)], schema=schema)
        df.write.format("delta").mode("append").option("mergeSchema", "true").saveAsTable(table_name)
        logger.debug(f"Saved metadata to {table_name}", show_in_ui=False)
    except Exception as e:
        logger.error(f"Failed to save metadata to Delta", exception=e)
        raise


def authenticate_powerbi(
    tenant_id: str,
    client_id: str,
    client_secret: str
) -> Optional[str]:
    try:
        logger.info("Authenticating with PowerBI...")
        
        authority = f"https://login.microsoftonline.com/{tenant_id}"
        app = msal.ConfidentialClientApplication(
            client_id=client_id,
            authority=authority,
            client_credential=client_secret
        )
        
        result = app.acquire_token_for_client(
            scopes=["https://analysis.windows.net/powerbi/api/.default"]
        )
        
        if "access_token" not in result:
            error_msg = result.get('error_description', 'Unknown error')
            logger.error(f"Authentication failed: {error_msg}")
            return None
        
        logger.success("PowerBI authentication successful")
        return result['access_token']
        
    except Exception as e:
        logger.error(f"Authentication error", exception=e)
        return None


def get_report_details(token: str, workspace_id: str, report_id: str) -> Optional[Dict]:
    try:
        headers = {'Authorization': f'Bearer {token}'}
        response = requests.get(
            f"https://api.powerbi.com/v1.0/myorg/groups/{workspace_id}/reports/{report_id}",
            headers=headers
        )
        response.raise_for_status()
        
        return response.json()
        
    except Exception as e:
        logger.error(f"Error getting report details", exception=e, show_in_ui=False)
        return None


def export_powerbi_dashboard(
    workspace_id: str,
    report_id: str,
    token: str,
    session_id: str,
    dashboard_name: Optional[str] = None,
    export_format: str = "PDF",
    max_retries: int = 3,
    poll_interval: int = 5
) -> Dict:
    
    start_time = time.time()
    export_id = generate_export_id()
    timestamp = datetime.now()
    
    if not dashboard_name:
        report_details = get_report_details(token, workspace_id, report_id)
        dashboard_name = report_details.get('name', report_id) if report_details else report_id
    
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    for attempt in range(max_retries):
        try:
            pages_url = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace_id}/reports/{report_id}/pages"
            
            print(f"Fetching all report pages for Report ID: {report_id}...")
            pages_response = requests.get(pages_url, headers=headers)
            pages_response.raise_for_status()
            
            all_pages = pages_response.json().get('value', [])
            
            visible_page_configs = [
                {"pageName": page['name']} 
                for page in all_pages 
                if page.get('visibility') == 0 or page.get('visibility') is None
            ]
            
            print(f"Found {len(visible_page_configs)} visible pages to export.")

            export_url = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace_id}/reports/{report_id}/ExportTo"
            
            export_request = {
                "format": export_format,
                "powerBIReportConfiguration": {
                    "settings": {
                        "includeHiddenPages": False
                    },
                    "reportConfiguration": {
                        "pages": visible_page_configs
                    }
                }
            }
            
            print(f"Initiating export job (Attempt {attempt + 1})...")
            response = requests.post(export_url, json=export_request, headers=headers)
            response.raise_for_status()
            
            export_job_id = response.json()["id"]
            status_url = f"https://api.powerbi.com/v1.0/myorg/groups/{workspace_id}/reports/{report_id}/exports/{export_job_id}"
            
            while True:
                status_response = requests.get(status_url, headers=headers)
                status_response.raise_for_status()
                status_data = status_response.json()
                status = status_data["status"]
                
                print(f"Export Status: {status}")
                
                if status == "Succeeded":
                    file_url = status_data["resourceLocation"]
                    break
                elif status == "Failed":
                    error_details = status_data.get("error", {}).get("message", "Unknown Power BI error")
                    raise Exception(f"Power BI Export Failed: {error_details}")
                
                time.sleep(poll_interval)
            
            print("Downloading rendered PDF...")
            file_response = requests.get(file_url, headers=headers)
            file_response.raise_for_status()
            file_bytes = file_response.content
            
            ts = timestamp.strftime("%Y%m%d_%H%M%S")
            filename = f"{session_id}_full_report_{ts}.{export_format.lower()}"
            filepath = os.path.join(EXPORT_PATH, filename)
            
            os.makedirs(EXPORT_PATH, exist_ok=True)
            with open(filepath, "wb") as f:
                f.write(file_bytes)
            
            actual_page_count = 0
            try:
                import PyPDF2
                import io
                with io.BytesIO(file_bytes) as pdf_buf:
                    pdf_reader = PyPDF2.PdfReader(pdf_buf)
                    actual_page_count = len(pdf_reader.pages)
                print(f"Validation Success: PDF has {actual_page_count} pages.")
            except Exception as e:
                print(f"PDF Validation warning: {e}")

            result = {
                "export_id": export_id,
                "session_id": session_id,
                "source": "powerbi",
                "dashboard_id": report_id,
                "dashboard_name": dashboard_name,
                "workspace_id": workspace_id,
                "report_id": report_id,
                "export_format": export_format,
                "file_path": filepath,
                "filename": filename,
                "file_size_bytes": len(file_bytes),
                "file_size_mb": round(len(file_bytes) / (1024 * 1024), 2),
                "timestamp": timestamp,
                "export_status": "success",
                "export_duration_ms": int((time.time() - start_time) * 1000),
                "error": None
            }
            
            save_to_delta(result)
            return result
            
        except Exception as e:
            print(f"Attempt {attempt + 1} failed: {str(e)}")
            if attempt == max_retries - 1:
                error_result = {
                    "export_id": export_id,
                    "session_id": session_id,
                    "source": "powerbi",
                    "dashboard_id": report_id,
                    "dashboard_name": dashboard_name,
                    "workspace_id": workspace_id,
                    "report_id": report_id,
                    "export_status": "failed",
                    "timestamp": timestamp,
                    "error": str(e)
                }
                save_to_delta(error_result)
                return error_result
            
            time.sleep(2 ** attempt)


def export_from_url(
    url: str,
    tenant_id: str,
    client_id: str,
    client_secret: str,
    session_id: str
) -> Dict:

    logger.info(f"Parsing PowerBI URL...")
    parsed = parse_powerbi_url(url)
    
    if not parsed['workspace_id'] or not parsed['report_id']:
        logger.error('Could not parse PowerBI URL')
        return {
            'export_status': 'failed',
            'error': 'Could not parse PowerBI URL. Please check the format.'
        }
    
    logger.info(f"Workspace ID: {parsed['workspace_id']}")
    logger.info(f"Report ID: {parsed['report_id']}")
    
    token = authenticate_powerbi(tenant_id, client_id, client_secret)
    
    if not token:
        return {
            'export_status': 'failed',
            'error': 'Authentication failed'
        }

    result = export_powerbi_dashboard(
        workspace_id=parsed['workspace_id'],
        report_id=parsed['report_id'],
        token=token,
        session_id=session_id
    )
    
    return result
