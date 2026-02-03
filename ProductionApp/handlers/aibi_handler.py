import os
import time
from datetime import datetime
from pyspark.sql import SparkSession, Row
from pyspark.sql.types import *
from typing import Dict, Optional
import uuid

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
    return f"export_{uuid.uuid4().hex[:12]}"


def validate_pdf(file_bytes: bytes) -> bool:
    return file_bytes[:4] == b'%PDF'


def save_to_delta(result_dict: Dict, table_name: str = config.AIBI_METADATA_TABLE):
    try:
        spark = SparkSession.builder.getOrCreate()
        schema = get_metadata_schema()
        df = spark.createDataFrame([Row(**result_dict)], schema=schema)
        df.write.format("delta").mode("append").saveAsTable(table_name)
        logger.debug(f"Saved metadata to {table_name}", show_in_ui=False)
    except Exception as e:
        logger.error(f"Failed to save metadata to Delta", exception=e)
        raise


def upload_aibi_dashboard(
    file_bytes: bytes,
    filename: str,
    session_id: str,
    dashboard_name: Optional[str] = None
) -> Dict:
   
    start_time = time.time()
    export_id = generate_export_id()
    timestamp = datetime.now()
    
    logger.info(f"Starting AI BI upload: {filename}")
    
    try:
        logger.info("Validating PDF format...")
        if not validate_pdf(file_bytes):
            raise ValueError("Uploaded file is not a valid PDF")
        
        logger.success("PDF validation passed")
        
        display_name = dashboard_name or filename

        ts = timestamp.strftime("%Y%m%d_%H%M%S")
        clean_filename = filename.replace(" ", "_").replace(".pdf", "")
        new_filename = f"{session_id}_aibi_{clean_filename}_{ts}.pdf"
        
        filepath = os.path.join(config.AIBI_EXPORT_PATH, new_filename)

        os.makedirs(config.AIBI_EXPORT_PATH, exist_ok=True)

        logger.info(f"Saving file to: {filepath}")
        with open(filepath, "wb") as f:
            f.write(file_bytes)
        
        file_size_bytes = len(file_bytes)
        file_size_mb = file_size_bytes / (1024 * 1024)
        
        duration_ms = int((time.time() - start_time) * 1000)
        
        logger.success(f"Upload successful: {new_filename} ({file_size_mb:.2f} MB)")
        
        result = {
            "export_id": export_id,
            "session_id": session_id,
            "source": "aibi",
            "dashboard_id": export_id,
            "dashboard_name": display_name,
            "workspace_id": None,
            "report_id": None,
            "export_format": "PDF",
            "file_path": filepath,
            "filename": new_filename,
            "file_size_bytes": file_size_bytes,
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
        logger.error(f"Upload failed: {error_msg}", exception=e)
        
        result = {
            "export_id": export_id,
            "session_id": session_id,
            "source": "aibi",
            "dashboard_id": None,
            "dashboard_name": dashboard_name or filename,
            "workspace_id": None,
            "report_id": None,
            "export_format": "PDF",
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


def get_latest_aibi_by_session(session_id: str) -> Optional[Dict]:
    spark = SparkSession.builder.getOrCreate()
    
    try:
        df = spark.sql(f"""
            SELECT * FROM {config.AIBI_METADATA_TABLE}
            WHERE session_id = '{session_id}'
            AND export_status = 'success'
            ORDER BY timestamp DESC
            LIMIT 1
        """)
        
        if df.count() == 0:
            return None
        
        row = df.first()
        return row.asDict()
        
    except Exception as e:
        logger.error(f"Error fetching AI BI data", exception=e, show_in_ui=False)
        return None


def get_all_aibi_by_session(session_id: str) -> list:
    spark = SparkSession.builder.getOrCreate()
    
    try:
        df = spark.sql(f"""
            SELECT * FROM {config.AIBI_METADATA_TABLE}
            WHERE session_id = '{session_id}'
            ORDER BY timestamp DESC
        """)
        
        return [row.asDict() for row in df.collect()]
        
    except Exception as e:
        logger.error(f"Error fetching AI BI data", exception=e, show_in_ui=False)
        return []


def delete_aibi_upload(export_id: str) -> bool:
    spark = SparkSession.builder.getOrCreate()
    
    try:
        df = spark.sql(f"""
            SELECT file_path FROM {config.AIBI_METADATA_TABLE}
            WHERE export_id = '{export_id}'
        """)
        
        if df.count() == 0:
            logger.warning(f"Export ID not found: {export_id}")
            return False
        
        file_path = df.first()['file_path']
        
        if file_path and os.path.exists(file_path):
            os.remove(file_path)
            logger.info(f"Deleted file: {file_path}", show_in_ui=False)
        
        spark.sql(f"""
            UPDATE {config.AIBI_METADATA_TABLE}
            SET export_status = 'deleted'
            WHERE export_id = '{export_id}'
        """)
        
        logger.success(f"Upload deleted: {export_id}")
        return True
        
    except Exception as e:
        logger.error(f"Error deleting upload", exception=e)
        return False
