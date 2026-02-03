from typing import Optional
import config


def get_secret(scope: str, key: str) -> Optional[str]:

    try:
        from pyspark.dbutils import DBUtils
        from pyspark.sql import SparkSession
        
        spark = SparkSession.builder.getOrCreate()
        dbutils = DBUtils(spark)
        
        return dbutils.secrets.get(scope=scope, key=key)
    
    except Exception:
        return None


def get_stage1_token() -> Optional[str]:
    if config.USE_DATABRICKS_SECRETS:
        return get_secret(config.SECRETS_SCOPE, config.STAGE1_TOKEN_KEY)
    return None


def get_stage2_token() -> Optional[str]:
    if config.USE_DATABRICKS_SECRETS:
        return get_secret(config.SECRETS_SCOPE, config.STAGE2_TOKEN_KEY)
    return None


def get_powerbi_credentials() -> dict:
    if config.USE_DATABRICKS_SECRETS:
        return {
            'tenant_id': get_secret(config.POWERBI_SECRETS_SCOPE, config.POWERBI_TENANT_ID_KEY),
            'client_id': get_secret(config.POWERBI_SECRETS_SCOPE, config.POWERBI_CLIENT_ID_KEY),
            'client_secret': get_secret(config.POWERBI_SECRETS_SCOPE, config.POWERBI_CLIENT_SECRET_KEY)
        }
    return {}


def get_thoughtspot_credentials() -> dict:
    if config.USE_DATABRICKS_SECRETS:
        return {
            'username': get_secret(config.THOUGHTSPOT_SECRETS_SCOPE, config.THOUGHTSPOT_USERNAME_KEY),
            'secret_key': get_secret(config.THOUGHTSPOT_SECRETS_SCOPE, config.THOUGHTSPOT_SECRET_KEY)
        }
    return {}


def is_secrets_configured() -> bool:
    if not config.USE_DATABRICKS_SECRETS:
        return False

    try:
        token = get_stage1_token()
        return token is not None
    except Exception:
        return False