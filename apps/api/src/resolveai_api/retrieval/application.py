from resolveai_api.db.session import TenantDatabase
from resolveai_api.security.context import TenantContext

from .schemas import DocumentIngest, IngestedDocument, RetrievalQuery, RetrievalResponse
from .service import KnowledgeRepository, require_knowledge_admin


class KnowledgeApplication:
    def __init__(self, database: TenantDatabase) -> None:
        self.database = database

    async def ingest(self, context: TenantContext, payload: DocumentIngest) -> IngestedDocument:
        async with self.database.session(context) as session:
            await require_knowledge_admin(session, context)
            return await KnowledgeRepository(session, context).ingest(payload)

    async def retrieve(self, context: TenantContext, query: RetrievalQuery) -> RetrievalResponse:
        async with self.database.session(context) as session:
            return await KnowledgeRepository(session, context).retrieve(query)
