import streamlit as st
import os
from datetime import datetime
import config
from utils import logger, SessionManager, get_stage1_token, get_stage2_token, is_secrets_configured
from handlers import upload_aibi_dashboard, powerbi_export_from_url, thoughtspot_export_from_url
from inference import compare_dashboards_two_stage

st.set_page_config(
    page_title=config.APP_TITLE,
    page_icon=config.APP_ICON,
    layout=config.LAYOUT,
    initial_sidebar_state="expanded"
)

SessionManager.initialize()

def render_sidebar():

    with st.sidebar:
        st.title("🔄 Dashboard Validator")
        
        st.divider()
        
        session_info = SessionManager.get_session_info()
        
        st.subheader("📋 Current Session")
        st.code(session_info['session_id'], language=None)
        st.caption(f"Created: {session_info['created_at'].strftime('%Y-%m-%d %H:%M:%S')}")
        
        st.divider()
        
        st.subheader("📊 Progress")
        
        current_step = session_info['current_step']
        
        steps = [
            ("1️⃣ Export Source", session_info['has_source_export']),
            ("2️⃣ Upload AI BI", session_info['has_aibi_upload']),
            ("3️⃣ Run Validation", session_info['has_validation'])
        ]
        
        for step_name, is_complete in steps:
            if is_complete:
                st.success(f"✅ {step_name}")
            else:
                st.info(f"⏳ {step_name}")
        
        st.divider()
        
        if st.button("🔄 Start New Session", use_container_width=True):
            SessionManager.reset_session()
            st.rerun()
        
        if st.session_state.validation_history:
            st.divider()
            st.subheader("📚 History")
            st.caption(f"{len(st.session_state.validation_history)} validation(s) completed")


def render_step1_source_export():
    st.header("Step 1: Export Source BI Dashboard")
    
    source_tool = st.radio(
        "Select Source BI Tool",
        options=["PowerBI", "ThoughtSpot"],
        horizontal=True,
        key="source_tool_selection"
    )
    
    st.session_state.source_tool = source_tool.lower()
    
    st.divider()
    
    if source_tool == "PowerBI":
        render_powerbi_export()
    else:
        render_thoughtspot_export()


def render_powerbi_export():
    st.subheader("🔷 PowerBI Export")
    
    with st.form("powerbi_export_form"):
        st.markdown("**Enter PowerBI Credentials and URL**")
        
        col1, col2 = st.columns(2)
        
        with col1:
            tenant_id = st.text_input(
                "Tenant ID",
                type="password",
                help="Azure AD Tenant ID"
            )
            client_id = st.text_input(
                "Client ID",
                type="password",
                help="Azure AD Client ID"
            )
        
        with col2:
            client_secret = st.text_input(
                "Client Secret",
                type="password",
                help="Azure AD Client Secret"
            )
        
        powerbi_url = st.text_input(
            "PowerBI Report URL",
            placeholder="https://app.powerbi.com/groups/{workspace_id}/reports/{report_id}",
            help="Full URL to the PowerBI report"
        )
        
        submit = st.form_submit_button("📥 Export Dashboard", use_container_width=True)
        
        if submit:
            if not all([tenant_id, client_id, client_secret, powerbi_url]):
                st.error("❌ Please fill in all fields")
                return
            
            with st.spinner("Exporting PowerBI dashboard..."):
                try:
                    result = powerbi_export_from_url(
                        url=powerbi_url,
                        tenant_id=tenant_id,
                        client_id=client_id,
                        client_secret=client_secret,
                        session_id=SessionManager.get_session_id()
                    )
                    
                    if result.get('export_status') == 'success':
                        SessionManager.save_source_export(result)
                        st.success("✅ PowerBI dashboard exported successfully!")
                        st.balloons()
                        st.rerun()
                    else:
                        st.error(f"❌ Export failed: {result.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {str(e)}")


def render_thoughtspot_export():
    """Render ThoughtSpot export interface"""
    st.subheader("🔷 ThoughtSpot Export")
    
    with st.form("thoughtspot_export_form"):
        st.markdown("**Enter ThoughtSpot Credentials and Liveboard ID**")
        
        col1, col2 = st.columns(2)
        
        with col1:
            base_url = st.text_input(
                "ThoughtSpot URL",
                placeholder="https://my-company.thoughtspot.cloud",
                help="Your ThoughtSpot instance URL (without trailing slash)"
            )
            
            username = st.text_input(
                "Username",
                help="ThoughtSpot username"
            )
        
        with col2:
            auth_method = st.radio(
                "Authentication Method",
                options=["Password", "Secret Key"],
                horizontal=True
            )
            
            if auth_method == "Password":
                password = st.text_input(
                    "Password",
                    type="password",
                    help="ThoughtSpot password"
                )
                secret_key = None
            else:
                password = None
                secret_key = st.text_input(
                    "Secret Key",
                    type="password",
                    help="ThoughtSpot API secret key"
                )
        
   
        liveboard_input = st.text_input(
            "Liveboard URL or ID",
            placeholder="https://...thoughtspot.cloud/#/pinboard/xxx-xxx-xxx",
            help="Full Liveboard URL or just the Liveboard ID"
        )
        
        dashboard_name = st.text_input(
            "Dashboard Name (optional)",
            placeholder="Q4 Sales Dashboard",
            help="Custom name for this dashboard"
        )
        
        submit = st.form_submit_button("📥 Export Liveboard", use_container_width=True)
        
        if submit:
            if not all([base_url, username, liveboard_input]):
                st.error("❌ Please fill in required fields (URL, Username, Liveboard)")
                return
            
            if not password and not secret_key:
                st.error("❌ Please provide either Password or Secret Key")
                return
            
            with st.spinner("Exporting ThoughtSpot Liveboard..."):
                try:
                    from handlers.thoughtspot_handler import parse_thoughtspot_url
                    
                    if liveboard_input.startswith('http'):
                        liveboard_id = parse_thoughtspot_url(liveboard_input)
                        if not liveboard_id:
                            st.error("❌ Could not parse Liveboard ID from URL")
                            return
                    else:
                        liveboard_id = liveboard_input.strip()
                    
                    st.info(f"Using Liveboard ID: {liveboard_id}")
                    
                    result = thoughtspot_export_from_url(
                        base_url=base_url,
                        liveboard_id=liveboard_id,
                        username=username,
                        password=password,
                        secret_key=secret_key,
                        session_id=SessionManager.get_session_id(),
                        dashboard_name=dashboard_name if dashboard_name else None
                    )
                    
                    if result.get('export_status') == 'success':
                        SessionManager.save_source_export(result)
                        st.success("✅ ThoughtSpot Liveboard exported successfully!")
                        st.balloons()
                        st.rerun()
                    else:
                        st.error(f"❌ Export failed: {result.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {str(e)}")


def render_step2_aibi_upload():
    st.header("Step 2: Upload AI BI Dashboard")
    
    # Show source export info
    if st.session_state.source_export_result:
        source_result = st.session_state.source_export_result
        
        st.success(f"✅ Source: {source_result['dashboard_name']}")
        st.caption(f"Exported: {source_result['timestamp'].strftime('%Y-%m-%d %H:%M:%S')} | "
                  f"Size: {source_result['file_size_mb']} MB")
    
    st.divider()
    
    st.subheader("📤 Upload AI BI Dashboard PDF")
    
    uploaded_file = st.file_uploader(
        "Choose AI BI dashboard PDF",
        type=['pdf'],
        help=f"Maximum file size: {config.MAX_FILE_SIZE_MB} MB"
    )
    
    dashboard_name = st.text_input(
        "Dashboard Name (optional)",
        placeholder="Enter a custom name for this dashboard"
    )
    
    if st.button("⬆️ Upload Dashboard", use_container_width=True, disabled=uploaded_file is None):
        if uploaded_file:
  
            file_size_mb = uploaded_file.size / (1024 * 1024)
            
            if file_size_mb > config.MAX_FILE_SIZE_MB:
                st.error(f"❌ File too large. Maximum size: {config.MAX_FILE_SIZE_MB} MB")
                return
            
            with st.spinner("Uploading AI BI dashboard..."):
                try:
                    file_bytes = uploaded_file.read()
                    
                    result = upload_aibi_dashboard(
                        file_bytes=file_bytes,
                        filename=uploaded_file.name,
                        session_id=SessionManager.get_session_id(),
                        dashboard_name=dashboard_name if dashboard_name else None
                    )
                    
                    if result.get('export_status') == 'success':
                        SessionManager.save_aibi_upload(result)
                        st.success("✅ AI BI dashboard uploaded successfully!")
                        st.balloons()
                        st.rerun()
                    else:
                        st.error(f"❌ Upload failed: {result.get('error')}")
                
                except Exception as e:
                    st.error(f"❌ Error: {str(e)}")


def render_step3_validation():
    st.header("Step 3: Run Validation")
    
    # Show export summary
    col1, col2 = st.columns(2)
    
    with col1:
        st.subheader("📊 Source Dashboard")
        if st.session_state.source_export_result:
            result = st.session_state.source_export_result
            st.success(f"✅ {result['dashboard_name']}")
            st.caption(f"Tool: {result['source'].upper()}")
            st.caption(f"Size: {result['file_size_mb']} MB")
            st.caption(f"File: {result['filename']}")
        else:
            st.warning("⚠️ No source export")
    
    with col2:
        st.subheader("🤖 AI BI Dashboard")
        if st.session_state.aibi_upload_result:
            result = st.session_state.aibi_upload_result
            st.success(f"✅ {result['dashboard_name']}")
            st.caption(f"Tool: {result['source'].upper()}")
            st.caption(f"Size: {result['file_size_mb']} MB")
            st.caption(f"File: {result['filename']}")
        else:
            st.warning("⚠️ No AI BI upload")
    
    st.divider()
    
    # Validation configuration
    st.subheader("⚙️ Validation Configuration")
    
    # Check if secrets are configured
    secrets_available = is_secrets_configured()
    
    if secrets_available:
        st.info("ℹ️ Using API tokens from Databricks Secrets")
    
    col1, col2 = st.columns(2)
    
    with col1:
        stage1_endpoint = st.text_input(
            "Stage 1 Model Endpoint",
            value=config.DEFAULT_STAGE1_ENDPOINT,
            help="API endpoint for detailed analysis (Claude Opus)"
        )
        
        # Get token from secrets or manual input
        default_stage1_token = get_stage1_token() if secrets_available else ""
        
        stage1_token = st.text_input(
            "Stage 1 API Token",
            value=default_stage1_token,
            type="password",
            help="Authentication token for Stage 1 model" + 
                 (" (loaded from secrets)" if secrets_available else ""),
            disabled=secrets_available
        )
    
    with col2:
        stage2_endpoint = st.text_input(
            "Stage 2 Model Endpoint",
            value=config.DEFAULT_STAGE2_ENDPOINT,
            help="API endpoint for summarization (Claude Haiku)"
        )
        
        # Get token from secrets or manual input
        default_stage2_token = get_stage2_token() if secrets_available else ""
        
        stage2_token = st.text_input(
            "Stage 2 API Token",
            value=default_stage2_token,
            type="password",
            help="Authentication token for Stage 2 model" +
                 (" (loaded from secrets)" if secrets_available else ""),
            disabled=secrets_available
        )
    
    st.divider()
    
    # Run validation button
    ready = SessionManager.is_ready_for_validation()
    
    if not ready:
        st.warning("⚠️ Please complete Steps 1 and 2 before running validation")
    
    if st.button(
        "🚀 Run Validation",
        use_container_width=True,
        disabled=not ready or not stage1_token or not stage2_token,
        type="primary"
    ):
        with st.spinner("Running two-stage validation pipeline..."):
            try:
                source_result = st.session_state.source_export_result
                aibi_result = st.session_state.aibi_upload_result
                
                validation_result = compare_dashboards_two_stage(
                    source_pdf_path=source_result['file_path'],
                    aibi_pdf_path=aibi_result['file_path'],
                    stage1_endpoint=stage1_endpoint,
                    stage2_endpoint=stage2_endpoint,
                    token=stage1_token,  
                    session_id=SessionManager.get_session_id(),
                    source_tool=st.session_state.source_tool,
                    stage1_model='opus',
                    stage2_model='haiku'
                )
                
                if validation_result.get('validation_status') == 'success':
                    SessionManager.save_validation_result(validation_result)
                    st.success("✅ Validation completed successfully!")
                    st.balloons()
                else:
                    st.error(f"❌ Validation failed: {validation_result.get('error')}")
            
            except Exception as e:
                st.error(f"❌ Error: {str(e)}")
                logger.error("Validation error", exception=e)


def render_validation_results():
    """Display validation results"""
    if not st.session_state.validation_result:
        return
    
    st.divider()
    st.header("📊 Validation Results")
    
    result = st.session_state.validation_result
    
    # Tabs for different views
    tab1, tab2, tab3 = st.tabs(["📋 Executive Summary", "🔍 Detailed Analysis", "📥 Download"])
    
    with tab1:
        st.subheader("Executive Summary")
        if result.get('executive_summary'):
            st.markdown(result['executive_summary'])
        else:
            st.warning("No summary available")
    
    with tab2:
        st.subheader("Detailed Analysis")
        if result.get('detailed_analysis'):
            with st.expander("View Full Analysis", expanded=False):
                st.markdown(result['detailed_analysis'])
        else:
            st.warning("No detailed analysis available")
    
    with tab3:
        st.subheader("Download Results")
        
        # Create downloadable report
        report = f"""# Dashboard Migration Validation Report

**Session ID:** {result['session_id']}
**Validation ID:** {result['validation_id']}
**Date:** {result['timestamp'].strftime('%Y-%m-%d %H:%M:%S')}
**Source Tool:** {result['source_tool'].upper()}
**Duration:** {result['duration_ms']/1000:.1f}s

---

## Executive Summary

{result.get('executive_summary', 'N/A')}

---

## Detailed Analysis

{result.get('detailed_analysis', 'N/A')}
"""
        
        st.download_button(
            label="📥 Download Report (Markdown)",
            data=report,
            file_name=f"validation_report_{result['validation_id']}.md",
            mime="text/markdown",
            use_container_width=True
        )


def main():
    """Main application"""
    
    st.title("🔄 Dashboard Migration Validator")
    st.caption("Validate BI dashboard migrations using vision AI models")

    render_sidebar()

    session_info = SessionManager.get_session_info()
    current_step = session_info['current_step']

    if current_step == 1 or not session_info['has_source_export']:
        render_step1_source_export()
    
    elif current_step == 2 or not session_info['has_aibi_upload']:
        render_step2_aibi_upload()
    
    elif current_step >= 3:
        render_step3_validation()

        if session_info['has_validation']:
            render_validation_results()

    st.divider()
    st.caption(f"Session: {session_info['session_id']} | Step: {current_step}/3")


if __name__ == "__main__":
    main()
