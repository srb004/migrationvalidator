import streamlit as st
import uuid
from datetime import datetime
from typing import Optional, Dict, Any

class SessionManager:  
    @staticmethod
    def initialize():
        if 'session_id' not in st.session_state:
            st.session_state.session_id = SessionManager.generate_session_id()
        
        if 'session_created_at' not in st.session_state:
            st.session_state.session_created_at = datetime.now()
        
        if 'current_step' not in st.session_state:
            st.session_state.current_step = 1
        
        if 'source_tool' not in st.session_state:
            st.session_state.source_tool = None
        
        if 'source_export_result' not in st.session_state:
            st.session_state.source_export_result = None
        
        if 'aibi_upload_result' not in st.session_state:
            st.session_state.aibi_upload_result = None
        
        if 'validation_result' not in st.session_state:
            st.session_state.validation_result = None
        
        if 'validation_history' not in st.session_state:
            st.session_state.validation_history = []
    
    @staticmethod
    def generate_session_id() -> str:
        timestamp = datetime.now().strftime('%Y%m%d_%H%M%S')
        unique_id = uuid.uuid4().hex[:8]
        return f"session_{timestamp}_{unique_id}"
    
    @staticmethod
    def get_session_id() -> str:
        return st.session_state.get('session_id', SessionManager.generate_session_id())
    
    @staticmethod
    def reset_session():
        keys_to_keep = ['validation_history']
        
        history = st.session_state.get('validation_history', [])
        
        for key in list(st.session_state.keys()):
            del st.session_state[key]

        SessionManager.initialize()
        st.session_state.validation_history = history
    
    @staticmethod
    def set_step(step: int):
        st.session_state.current_step = step
    
    @staticmethod
    def get_step() -> int:
        return st.session_state.get('current_step', 1)
    
    @staticmethod
    def save_source_export(result: Dict[str, Any]):
        st.session_state.source_export_result = result
        if result.get('export_status') == 'success':
            st.session_state.current_step = 2
    
    @staticmethod
    def save_aibi_upload(result: Dict[str, Any]):

        st.session_state.aibi_upload_result = result
        if result.get('export_status') == 'success':
            st.session_state.current_step = 3
    
    @staticmethod
    def save_validation_result(result: Dict[str, Any]):
        st.session_state.validation_result = result
        
        history_entry = {
            'session_id': SessionManager.get_session_id(),
            'timestamp': datetime.now(),
            'source_tool': st.session_state.source_tool,
            'result': result
        }
        st.session_state.validation_history.append(history_entry)
    
    @staticmethod
    def is_ready_for_validation() -> bool:
        source_ready = (
            st.session_state.source_export_result is not None and
            st.session_state.source_export_result.get('export_status') == 'success'
        )
        
        aibi_ready = (
            st.session_state.aibi_upload_result is not None and
            st.session_state.aibi_upload_result.get('export_status') == 'success'
        )
        
        return source_ready and aibi_ready
    
    @staticmethod
    def get_session_info() -> Dict[str, Any]:
        return {
            'session_id': SessionManager.get_session_id(),
            'created_at': st.session_state.get('session_created_at'),
            'current_step': SessionManager.get_step(),
            'source_tool': st.session_state.get('source_tool'),
            'has_source_export': st.session_state.source_export_result is not None,
            'has_aibi_upload': st.session_state.aibi_upload_result is not None,
            'has_validation': st.session_state.validation_result is not None,
            'ready_for_validation': SessionManager.is_ready_for_validation()
        }