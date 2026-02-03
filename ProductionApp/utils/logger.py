import logging
import streamlit as st
from datetime import datetime
from typing import Optional
import config

class AppLogger:
    def __init__(self, name: str = "VisionValidator"):
        self.logger = logging.getLogger(name)
        self.logger.setLevel(getattr(logging, config.LOG_LEVEL))

        if not self.logger.handlers:
            handler = logging.StreamHandler()
            handler.setFormatter(logging.Formatter(config.LOG_FORMAT))
            self.logger.addHandler(handler)
    
    def _log_to_streamlit(self, level: str, message: str, **kwargs):
        timestamp = datetime.now().strftime("%H:%M:%S")
        
        if level == "INFO":
            st.info(f"🔵 [{timestamp}] {message}", icon="ℹ️")
        elif level == "SUCCESS":
            st.success(f"✅ [{timestamp}] {message}", icon="✅")
        elif level == "WARNING":
            st.warning(f"⚠️ [{timestamp}] {message}", icon="⚠️")
        elif level == "ERROR":
            st.error(f"❌ [{timestamp}] {message}", icon="🚨")
        elif level == "DEBUG":
            if config.LOG_LEVEL == "DEBUG":
                st.code(f"🔍 [{timestamp}] {message}")
    
    def info(self, message: str, show_in_ui: bool = True, **kwargs):
        self.logger.info(message, **kwargs)
        if show_in_ui:
            self._log_to_streamlit("INFO", message)
    
    def success(self, message: str, show_in_ui: bool = True, **kwargs):
        self.logger.info(f"SUCCESS: {message}", **kwargs)
        if show_in_ui:
            self._log_to_streamlit("SUCCESS", message)
    
    def warning(self, message: str, show_in_ui: bool = True, **kwargs):
        self.logger.warning(message, **kwargs)
        if show_in_ui:
            self._log_to_streamlit("WARNING", message)
    
    def error(self, message: str, show_in_ui: bool = True, exception: Optional[Exception] = None, **kwargs):
        if exception:
            self.logger.error(f"{message}: {str(exception)}", exc_info=True, **kwargs)
        else:
            self.logger.error(message, **kwargs)
        
        if show_in_ui:
            self._log_to_streamlit("ERROR", message)
    
    def debug(self, message: str, show_in_ui: bool = False, **kwargs):
        self.logger.debug(message, **kwargs)
        if show_in_ui:
            self._log_to_streamlit("DEBUG", message)
    
    def progress(self, message: str, step: int, total_steps: int):
        progress_pct = step / total_steps
        st.progress(progress_pct, text=f"Step {step}/{total_steps}: {message}")
        self.logger.info(f"Progress: {step}/{total_steps} - {message}")

logger = AppLogger()