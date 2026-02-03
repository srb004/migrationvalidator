import base64
import requests
import json
from typing import Dict, Optional
from datetime import datetime
from pyspark.sql import SparkSession, Row
from pyspark.sql.types import *

import config
from utils.logger import logger


def get_validation_results_schema():
    return StructType([
        StructField("validation_id", StringType(), True),
        StructField("session_id", StringType(), True),
        StructField("source_tool", StringType(), True),
        StructField("source_file_path", StringType(), True),
        StructField("target_file_path", StringType(), True),
        StructField("stage1_model", StringType(), True),
        StructField("stage2_model", StringType(), True),
        StructField("detailed_analysis", StringType(), True),
        StructField("executive_summary", StringType(), True),
        StructField("validation_status", StringType(), True),
        StructField("timestamp", TimestampType(), True),
        StructField("duration_ms", IntegerType(), True),
        StructField("error", StringType(), True)
    ])


def encode_pdf_to_base64(pdf_path: str) -> str:
    logger.info(f"Encoding PDF: {pdf_path}", show_in_ui=False)
    with open(pdf_path, "rb") as pdf_file:
        return base64.b64encode(pdf_file.read()).decode('utf-8')


def get_stage1_analysis_prompt(source_tool: str) -> str:

    return f"""You are an expert dashboard analyzer performing deep visual inspection for migration validation.

**Your Task:** Analyze these two dashboards in extreme detail:
- **Dashboard 1 (Source):** {source_tool.title()} dashboard
- **Dashboard 2 (Target):** AI BI migrated dashboard

**CRITICAL: Perform comprehensive OCR and visual extraction on BOTH dashboards.**

## Required Analysis

### 1. OCR & TEXT EXTRACTION
Extract ALL text visible in both dashboards:
- **Dashboard titles and headers**
- **All KPI labels and their exact values** (e.g., "Revenue: $1.2M")
- **Chart titles and axis labels**
- **Legend items**
- **Filter labels and selected values**
- **Footnotes or annotations**
- **Any descriptive text**

Format as:
```
SOURCE DASHBOARD TEXT:
- Title: [exact text]
- KPI 1: [label] = [value]
- KPI 2: [label] = [value]
- Chart 1 Title: [text]
- X-axis labels: [list]
- Y-axis labels: [list]
...

TARGET DASHBOARD TEXT:
- [same structure]
```

### 2. VISUAL ELEMENT INVENTORY
List every visual component in both dashboards:
- **Chart Types:** Bar, Line, Pie, Table, Gauge, Map, etc.
- **Number of charts per dashboard**
- **Chart positions:** Top-left, center, bottom-right, etc.
- **Color schemes:** Primary colors used
- **Visual hierarchy:** Which elements are emphasized

### 3. LAYOUT STRUCTURE
- **Grid/column structure:** How is space divided?
- **Element spacing:** Tight vs. loose
- **Alignment:** Left, center, right, justified
- **White space usage**
- **Visual balance**

### 4. DATA ACCURACY CHECK
Compare extracted data values:
- Do KPI values match exactly?
- Do chart data points align?
- Are filters showing the same selections?
- Any discrepancies in numbers?

### 5. STRUCTURAL DIFFERENCES
Identify what changed:
- **Added elements** (present in target, not in source)
- **Removed elements** (present in source, not in target)
- **Modified elements** (present in both but changed)
- **Repositioned elements**

**Be extremely thorough. This detailed analysis will be summarized in the next stage.**"""


def get_stage2_summarization_prompt() -> str:

    return """You are a migration validation expert creating an executive summary.

You will receive detailed visual analysis findings from a dashboard migration comparison.

**Your Task:** Transform the technical analysis into a clear, actionable migration validation report.

## Required Report Structure

### EXECUTIVE SUMMARY
- **Migration Quality:** [Excellent/Good/Fair/Poor/Critical]
- **Overall Similarity Score:** [0-100%]
- **Ready for Production:** [Yes/No]
- **Top Priority Action:** [Most critical item to address]

### MIGRATION ACCURACY (Score: X/10)
- **Data Completeness:** Are all KPIs and metrics preserved?
- **Value Accuracy:** Do numbers match exactly?
- **Missing Elements:** List any charts/metrics not migrated
- **Data Integrity Issues:** Any calculation or display errors

### VISUAL CONSISTENCY (Score: X/10)
- **Layout Match:** How similar is the structure?
- **Color Scheme:** Consistency assessment
- **Typography:** Font and text rendering
- **Visual Hierarchy:** Information priority preserved?

### USER EXPERIENCE (Score: X/10)
- **Dashboard Clarity:** Is information easy to find?
- **Visual Balance:** Proper use of space
- **Readability:** Text legibility and contrast
- **Navigation:** Filter and interaction clarity

### DETAILED FINDINGS

#### ✅ Successfully Migrated
- [List elements that migrated perfectly]

#### ⚠️ Acceptable Differences
- [List minor differences that don't impact functionality]

#### ❌ Critical Issues
- [List problems that must be fixed before production]

### SCORING BREAKDOWN

| Category | Score | Weight | Weighted Score |
|----------|-------|--------|---------------|
| Data Accuracy | X/10 | 40% | X.X |
| Layout Consistency | X/10 | 30% | X.X |
| Visual Design | X/10 | 20% | X.X |
| User Experience | X/10 | 10% | X.X |
| **TOTAL** | | | **XX.X/100** |

### PRIORITY RECOMMENDATIONS

#### Must Fix (Critical - P0)
1. [Issue] - Impact: [High/Medium/Low]

#### Should Fix (Important - P1)
1. [Issue] - Impact: [High/Medium/Low]

#### Nice to Have (Enhancement - P2)
1. [Improvement suggestion]

### MIGRATION QUALITY VERDICT

Based on the overall score:
- **90-100%:** ✅ EXCELLENT - Production ready
- **75-89%:** ✅ GOOD - Minor fixes recommended
- **60-74%:** ⚠️ FAIR - Review and fixes needed
- **40-59%:** ⚠️ POOR - Significant rework required
- **0-39%:** ❌ CRITICAL - Migration failed, start over

**Final Recommendation:** [Clear go/no-go decision with justification]

**Be decisive, specific, and actionable. Include exact issues found and clear next steps.**"""


def run_stage1_analysis(
    source_pdf_b64: str,
    target_pdf_b64: str,
    model_endpoint: str,
    token: str,
    source_tool: str,
    model: str = 'opus'
) -> Dict:
    
    logger.info(f"Stage 1: Running detailed analysis with {model.upper()}")
    
    prompt = get_stage1_analysis_prompt(source_tool)
    
    payload = {
        "messages": [
            {
                "role": "user",
                "content": [
                    {"type": "text", "text": prompt},
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": source_pdf_b64
                        }
                    },
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": "application/pdf",
                            "data": target_pdf_b64
                        }
                    }
                ]
            }
        ],
        "max_tokens": 8000,
        "temperature": 0.2
    }
    
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.post(model_endpoint, json=payload, headers=headers, timeout=180)
        response.raise_for_status()
        
        result = response.json()

        analysis = None
        if "choices" in result:
            analysis = result["choices"][0]["message"]["content"]
        elif "content" in result:
            if isinstance(result["content"], list):
                analysis = result["content"][0].get("text", "")
            else:
                analysis = result["content"]
        
        logger.success("Stage 1 analysis complete")
        
        return {
            "status": "success",
            "detailed_analysis": analysis,
            "model": model
        }
        
    except Exception as e:
        logger.error(f"Stage 1 analysis failed", exception=e)
        return {
            "status": "error",
            "error": str(e)
        }


def run_stage2_summarization(
    detailed_analysis: str,
    model_endpoint: str,
    token: str,
    model: str = 'haiku'
) -> Dict:
    
    logger.info(f"Stage 2: Generating summary with {model.upper()}")
    
    prompt = get_stage2_summarization_prompt()
    
    full_prompt = f"""{prompt}

---
## DETAILED ANALYSIS FROM STAGE 1

{detailed_analysis}

---

Now create the executive summary report following the structure above."""
    
    payload = {
        "messages": [
            {
                "role": "user",
                "content": full_prompt
            }
        ],
        "max_tokens": 4096,
        "temperature": 0.3
    }
    
    headers = {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json"
    }
    
    try:
        response = requests.post(model_endpoint, json=payload, headers=headers, timeout=120)
        response.raise_for_status()
        
        result = response.json()

        summary = None
        if "choices" in result:
            summary = result["choices"][0]["message"]["content"]
        elif "content" in result:
            if isinstance(result["content"], list):
                summary = result["content"][0].get("text", "")
            else:
                summary = result["content"]
        
        logger.success("Stage 2 summary complete")
        
        return {
            "status": "success",
            "summary": summary,
            "model": model
        }
        
    except Exception as e:
        logger.error(f"Stage 2 summarization failed", exception=e)
        return {
            "status": "error",
            "error": str(e)
        }


def save_validation_results(result_dict: Dict):
    try:
        spark = SparkSession.builder.getOrCreate()
        schema = get_validation_results_schema()
        df = spark.createDataFrame([Row(**result_dict)], schema=schema)
        df.write.format("delta").mode("append").saveAsTable(config.VALIDATION_RESULTS_TABLE)
        logger.debug(f"Saved validation results to {config.VALIDATION_RESULTS_TABLE}", show_in_ui=False)
    except Exception as e:
        logger.error(f"Failed to save validation results", exception=e)


def compare_dashboards_two_stage(
    source_pdf_path: str,
    aibi_pdf_path: str,
    stage1_endpoint: str,
    stage2_endpoint: str,
    token: str,
    session_id: str,
    source_tool: str = 'powerbi',
    stage1_model: str = 'opus',
    stage2_model: str = 'haiku'
) -> Dict:
    
    import uuid
    import time
    
    validation_id = str(uuid.uuid4())
    timestamp = datetime.now()
    start_time = time.time()
    
    logger.info("=" * 60)
    logger.info("Starting Two-Stage Vision Validation Pipeline")
    logger.info("=" * 60)
    
    try:
        logger.info("Encoding PDF files...")
        source_b64 = encode_pdf_to_base64(source_pdf_path)
        aibi_b64 = encode_pdf_to_base64(aibi_pdf_path)
        logger.success("PDFs encoded successfully")

        logger.info("-" * 60)
        stage1_result = run_stage1_analysis(
            source_pdf_b64=source_b64,
            target_pdf_b64=aibi_b64,
            model_endpoint=stage1_endpoint,
            token=token,
            source_tool=source_tool,
            model=stage1_model
        )
        
        if stage1_result["status"] != "success":
            raise Exception(f"Stage 1 failed: {stage1_result.get('error')}")

        logger.info("-" * 60)
        stage2_result = run_stage2_summarization(
            detailed_analysis=stage1_result["detailed_analysis"],
            model_endpoint=stage2_endpoint,
            token=token,
            model=stage2_model
        )
        
        if stage2_result["status"] != "success":
            raise Exception(f"Stage 2 failed: {stage2_result.get('error')}")
        
        duration_ms = int((time.time() - start_time) * 1000)
        
        logger.info("=" * 60)
        logger.success(f"Validation Complete ({duration_ms/1000:.1f}s)")
        logger.info("=" * 60)
        
        result = {
            "validation_id": validation_id,
            "session_id": session_id,
            "source_tool": source_tool,
            "source_file_path": source_pdf_path,
            "target_file_path": aibi_pdf_path,
            "stage1_model": stage1_model,
            "stage2_model": stage2_model,
            "detailed_analysis": stage1_result["detailed_analysis"],
            "executive_summary": stage2_result["summary"],
            "validation_status": "success",
            "timestamp": timestamp,
            "duration_ms": duration_ms,
            "error": None
        }

        logger.info("Saving validation results...")
        save_validation_results(result)
        logger.success("Results saved to Delta table")
        
        return result
        
    except Exception as e:
        duration_ms = int((time.time() - start_time) * 1000)
        logger.error(f"Validation failed: {str(e)}", exception=e)
        
        result = {
            "validation_id": validation_id,
            "session_id": session_id,
            "source_tool": source_tool,
            "source_file_path": source_pdf_path,
            "target_file_path": aibi_pdf_path,
            "stage1_model": stage1_model,
            "stage2_model": stage2_model,
            "detailed_analysis": None,
            "executive_summary": None,
            "validation_status": "failed",
            "timestamp": timestamp,
            "duration_ms": duration_ms,
            "error": str(e)
        }
        
        save_validation_results(result)
        
        return result