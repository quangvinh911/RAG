import os
import sys
import unittest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# Adjust python path to include backend root
sys.path.append(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.base import Base, User, Tenant, Document
from app.core import security
from app.api import deps

# In-memory SQLite DB for clean unit testing of tenant isolation
TEST_DATABASE_URL = "sqlite:///:memory:"
engine = create_engine(TEST_DATABASE_URL, connect_args={"check_same_thread": False})
TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)

class TestTenantIsolation(unittest.TestCase):
    def setUp(self):
        # Create schemas
        Base.metadata.create_all(bind=engine)
        self.db = TestingSessionLocal()
        self.setup_data()

    def tearDown(self):
        self.db.close()
        Base.metadata.drop_all(bind=engine)

    def setup_data(self):
        # 1. Create two isolated tenants
        self.tenant_a = Tenant(name="Tenant A Corp")
        self.tenant_b = Tenant(name="Tenant B Ltd")
        self.db.add_all([self.tenant_a, self.tenant_b])
        self.db.commit()

        # Refresh to get IDs
        self.db.refresh(self.tenant_a)
        self.db.refresh(self.tenant_b)

        # 2. Create users associated with their respective tenants
        self.user_a = User(
            email="alice@tenant-a.com",
            hashed_password=security.get_password_hash("password_a"),
            tenant_id=self.tenant_a.id,
            role="owner"
        )
        self.user_b = User(
            email="bob@tenant-b.com",
            hashed_password=security.get_password_hash("password_b"),
            tenant_id=self.tenant_b.id,
            role="member"
        )
        self.db.add_all([self.user_a, self.user_b])
        self.db.commit()

        # 3. Create document entries inside database under respective tenants
        self.doc_a = Document(
            filename="confidential_sales_a.pdf",
            minio_key="local://local_storage/tenant_a/file1.pdf",
            tenant_id=self.tenant_a.id,
            status="done"
        )
        self.doc_b = Document(
            filename="marketing_strategy_b.docx",
            minio_key="local://local_storage/tenant_b/file2.docx",
            tenant_id=self.tenant_b.id,
            status="done"
        )
        self.db.add_all([self.doc_a, self.doc_b])
        self.db.commit()

    def test_database_query_tenant_isolation(self):
        """
        Verify that database queries for documents and users strictly isolate
        by tenant_id, preventing cross-tenant reads.
        """
        # Query documents for Tenant A
        docs_a = self.db.query(Document).filter(Document.tenant_id == self.tenant_a.id).all()
        self.assertEqual(len(docs_a), 1)
        self.assertEqual(docs_a[0].filename, "confidential_sales_a.pdf")
        
        # Verify Tenant A query does not contain Tenant B's files
        doc_names_a = [d.filename for d in docs_a]
        self.assertNotIn("marketing_strategy_b.docx", doc_names_a)

        # Query documents for Tenant B
        docs_b = self.db.query(Document).filter(Document.tenant_id == self.tenant_b.id).all()
        self.assertEqual(len(docs_b), 1)
        self.assertEqual(docs_b[0].filename, "marketing_strategy_b.docx")
        
        # Verify Tenant B query does not contain Tenant A's files
        doc_names_b = [d.filename for d in docs_b]
        self.assertNotIn("confidential_sales_a.pdf", doc_names_b)

    def test_jwt_claims_contain_tenant_id(self):
        """
        Verify that the generated JWT access token contains the correct
        tenant_id and role metadata, which is used server-side to isolate queries.
        """
        # Sign token for user A
        token_a = security.create_access_token(
            subject=self.user_a.id,
            tenant_id=self.user_a.tenant_id,
            role=self.user_a.role
        )
        
        # Decode and inspect payload
        from jose import jwt
        from app.core.config import settings
        
        payload = jwt.decode(token_a, settings.SECRET_KEY, algorithms=[settings.ALGORITHM])
        self.assertEqual(payload["sub"], self.user_a.id)
        self.assertEqual(payload["tenant_id"], self.tenant_a.id)
        self.assertEqual(payload["role"], "owner")

    def test_document_management_requires_owner_or_admin_role(self):
        """
        Verify that members can read/query workspace documents but cannot
        perform document management operations such as upload or delete.
        """
        checker = deps.require_roles({"owner", "admin"})

        self.assertEqual(checker(current_user=self.user_a), self.user_a)

        with self.assertRaises(Exception) as ctx:
            checker(current_user=self.user_b)

        self.assertEqual(ctx.exception.status_code, 403)

    def test_delete_cascades_strictly_to_tenant(self):
        """
        Verify that deleting a tenant cascades deletes to all of its users 
        and documents automatically.
        """
        self.db.delete(self.tenant_a)
        self.db.commit()

        # Verify documents and users for Tenant A are gone
        users_a = self.db.query(User).filter(User.tenant_id == self.tenant_a.id).all()
        docs_a = self.db.query(Document).filter(Document.tenant_id == self.tenant_a.id).all()
        
        self.assertEqual(len(users_a), 0)
        self.assertEqual(len(docs_a), 0)

        # Verify Tenant B is completely unaffected
        users_b = self.db.query(User).filter(User.tenant_id == self.tenant_b.id).all()
        docs_b = self.db.query(Document).filter(Document.tenant_id == self.tenant_b.id).all()
        
        self.assertEqual(len(users_b), 1)
        self.assertEqual(len(docs_b), 1)

if __name__ == "__main__":
    unittest.main()
