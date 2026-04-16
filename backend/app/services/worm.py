import os
import boto3
import hashlib
from datetime import datetime, timezone, timedelta
from fastapi import UploadFile, HTTPException
from sqlalchemy.orm import Session

from app.models import Documento

class WORMStorageService:
    def __init__(self):
        self.bucket_name = os.getenv("S3_WORM_BUCKET", "moneylayer-worm-vault")
        
        # In a real environment, you'd ensure valid AWS credentials are set
        try:
            self.s3_client = boto3.client(
                's3',
                aws_access_key_id=os.getenv("AWS_ACCESS_KEY_ID"),
                aws_secret_access_key=os.getenv("AWS_SECRET_ACCESS_KEY"),
                region_name=os.getenv("AWS_REGION", "us-east-1")
            )
        except Exception:
            self.s3_client = None

        # Lock retention time for Governance/Compliance mode
        self.lock_retention_days = int(os.getenv("WORM_RETENTION_DAYS", 365 * 5))

    def _generate_file_hash(self, file_content: bytes) -> str:
        return hashlib.sha256(file_content).hexdigest()

    def upload_document(self, db: Session, cooperado_id: int, tipo_documento: str, file: UploadFile, documento_anterior_id: int = None) -> Documento:
        if not self.s3_client:
            raise HTTPException(status_code=500, detail="S3 Client is not configured properly.")

        file_content = file.file.read()
        file_hash = self._generate_file_hash(file_content)
        
        # S3 Object Key: <cooperado_id>/<timestamp>_<filename>
        timestamp = int(datetime.now(timezone.utc).timestamp())
        object_key = f"{cooperado_id}/{timestamp}_{file.filename}"
        
        # Retain until period (Object Lock Governance Mode)
        retain_until = datetime.now(timezone.utc) + timedelta(days=self.lock_retention_days)

        try:
            # Puts object into WORM compliant storage
            self.s3_client.put_object(
                Bucket=self.bucket_name,
                Key=object_key,
                Body=file_content,
                ContentType=file.content_type,
                ObjectLockMode='GOVERNANCE',
                ObjectLockRetainUntilDate=retain_until
            )
        except Exception as e:
            raise HTTPException(status_code=500, detail=f"Failed to upload document to secure storage: {str(e)}")

        url_storage = f"s3://{self.bucket_name}/{object_key}"
        
        versao = 1
        # Implement versioning logically (never delete)
        if documento_anterior_id:
            old_doc = db.query(Documento).filter(
                Documento.id == documento_anterior_id,
                Documento.cooperado_id == cooperado_id,
                Documento.ativo == True
            ).first()
            
            if not old_doc:
                raise HTTPException(status_code=404, detail="Documento anterior não encontrado ou já inativo.")
            
            # Deactivate older version physically, but retain history
            old_doc.ativo = False
            versao = old_doc.versao + 1

        # Save record in the database
        novo_documento = Documento(
            cooperado_id=cooperado_id,
            tipo_documento=tipo_documento,
            url_storage=url_storage,
            hash_arquivo=file_hash,
            versao=versao,
            ativo=True,
            documento_anterior_id=documento_anterior_id
        )
        
        db.add(novo_documento)
        db.commit()
        db.refresh(novo_documento)
        
        return novo_documento

worm_service = WORMStorageService()
