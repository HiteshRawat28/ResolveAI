import hashlib
import re
from collections import defaultdict
from decimal import Decimal
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from resolveai_api.domain.enums import UserRole, UserStatus
from resolveai_api.domain.models import (
    AgentRun,
    AgentSourceUse,
    KnowledgeChunk,
    KnowledgeDocument,
    User,
)
from resolveai_api.security.context import TenantContext

from .embedding import DeterministicHashEmbedding, EmbeddingProvider
from .schemas import (
    AgentSourceView,
    DocumentIngest,
    IngestedDocument,
    KnowledgeCategory,
    RetrievalConflict,
    RetrievalQuery,
    RetrievalResponse,
    RetrievedSource,
)

MAX_CHUNK_CHARS = 800
SEMANTIC_MINIMUM = 0.35
RRF_CONSTANT = 60


class KnowledgeConflictError(ValueError):
    pass


class KnowledgeAuthorizationError(PermissionError):
    pass


class KnowledgeRepository:
    def __init__(
        self,
        session: AsyncSession,
        tenant: TenantContext,
        embedder: EmbeddingProvider | None = None,
    ) -> None:
        self.session = session
        self.tenant = tenant
        self.embedder = embedder or DeterministicHashEmbedding()

    async def ingest(self, payload: DocumentIngest) -> IngestedDocument:
        content = payload.content.strip()
        content_hash = hashlib.sha256(content.encode()).hexdigest()
        existing = await self.session.scalar(
            select(KnowledgeDocument).where(
                KnowledgeDocument.tenant_id == self.tenant.tenant_id,
                KnowledgeDocument.source_id == payload.source_id,
                KnowledgeDocument.version == payload.version,
            )
        )
        if existing is not None:
            if existing.content_hash != content_hash:
                raise KnowledgeConflictError(
                    "source version already exists with a different content hash"
                )
            count = await self.session.scalar(
                select(func.count())
                .select_from(KnowledgeChunk)
                .where(
                    KnowledgeChunk.tenant_id == self.tenant.tenant_id,
                    KnowledgeChunk.document_id == existing.id,
                )
            )
            return self._ingested(existing, int(count or 0), created=False)

        document = KnowledgeDocument(
            tenant_id=self.tenant.tenant_id,
            source_id=payload.source_id,
            category=payload.category.value,
            title=payload.title,
            version=payload.version,
            content_hash=content_hash,
            effective_from=payload.effective_from,
            effective_to=payload.effective_to,
            source_uri=payload.source_uri,
            metadata_json=payload.metadata,
        )
        self.session.add(document)
        await self.session.flush()
        chunks = self._chunks(content)
        for index, chunk_content in enumerate(chunks):
            self.session.add(
                KnowledgeChunk(
                    tenant_id=self.tenant.tenant_id,
                    document_id=document.id,
                    chunk_index=index,
                    content=chunk_content,
                    content_hash=hashlib.sha256(chunk_content.encode()).hexdigest(),
                    embedding=list(self.embedder.embed(chunk_content)),
                )
            )
        await self.session.flush()
        return self._ingested(document, len(chunks), created=True)

    async def retrieve(self, query: RetrievalQuery) -> RetrievalResponse:
        eligible = select(
            KnowledgeDocument.id.label("document_id"),
            func.row_number()
            .over(
                partition_by=KnowledgeDocument.source_id,
                order_by=(
                    KnowledgeDocument.effective_from.desc(),
                    KnowledgeDocument.version.desc(),
                ),
            )
            .label("effective_rank"),
        ).where(
            KnowledgeDocument.tenant_id == self.tenant.tenant_id,
            KnowledgeDocument.effective_from <= query.as_of,
            (KnowledgeDocument.effective_to.is_(None))
            | (KnowledgeDocument.effective_to > query.as_of),
        )
        if query.categories:
            eligible = eligible.where(
                KnowledgeDocument.category.in_([item.value for item in query.categories])
            )
        if query.metadata:
            eligible = eligible.where(KnowledgeDocument.metadata_json.contains(query.metadata))
        current_documents = eligible.subquery()
        ts_query = func.to_tsquery("english", self._lexical_query(query.text))
        lexical = func.ts_rank_cd(KnowledgeChunk.search_vector, ts_query).label("lexical_score")
        semantic = (
            1 - KnowledgeChunk.embedding.cosine_distance(list(self.embedder.embed(query.text)))
        ).label("semantic_score")
        statement = (
            select(KnowledgeChunk, KnowledgeDocument, lexical, semantic)
            .join(
                KnowledgeDocument,
                (KnowledgeDocument.tenant_id == KnowledgeChunk.tenant_id)
                & (KnowledgeDocument.id == KnowledgeChunk.document_id),
            )
            .join(
                current_documents,
                (current_documents.c.document_id == KnowledgeDocument.id)
                & (current_documents.c.effective_rank == 1),
            )
            .where(KnowledgeChunk.tenant_id == self.tenant.tenant_id)
        )
        rows = (await self.session.execute(statement)).all()
        candidates = [
            (chunk, document, max(float(lexical_score or 0), 0), float(semantic_score or 0))
            for chunk, document, lexical_score, semantic_score in rows
            if float(lexical_score or 0) > 0 or float(semantic_score or 0) >= SEMANTIC_MINIMUM
        ]
        lexical_ranks = {
            item[0].id: index
            for index, item in enumerate(
                sorted((item for item in candidates if item[2] > 0), key=lambda item: -item[2]),
                start=1,
            )
        }
        semantic_ranks = {
            item[0].id: index
            for index, item in enumerate(
                sorted(
                    (item for item in candidates if item[3] >= SEMANTIC_MINIMUM),
                    key=lambda item: -item[3],
                ),
                start=1,
            )
        }
        ranked: list[RetrievedSource] = []
        for chunk, document, lexical_score, semantic_score in candidates:
            hybrid_score = 0.0
            if chunk.id in lexical_ranks:
                hybrid_score += 1 / (RRF_CONSTANT + lexical_ranks[chunk.id])
            if chunk.id in semantic_ranks:
                hybrid_score += 1 / (RRF_CONSTANT + semantic_ranks[chunk.id])
            ranked.append(
                RetrievedSource(
                    document_id=document.id,
                    chunk_id=chunk.id,
                    source_id=document.source_id,
                    version=document.version,
                    category=KnowledgeCategory(document.category),
                    title=document.title,
                    effective_from=document.effective_from,
                    effective_to=document.effective_to,
                    excerpt=self._excerpt(chunk.content, query.text),
                    metadata=document.metadata_json,
                    lexical_score=lexical_score,
                    semantic_score=max(-1.0, min(semantic_score, 1.0)),
                    hybrid_score=hybrid_score,
                )
            )
        ranked.sort(
            key=lambda item: (
                -item.hybrid_score,
                -item.lexical_score,
                -item.semantic_score,
                item.source_id,
                item.version,
            )
        )
        sources = ranked[: query.limit]
        return RetrievalResponse(
            query=query.text,
            as_of=query.as_of,
            sources=sources,
            conflicts=self._conflicts(sources),
        )

    async def record_agent_sources(
        self,
        *,
        incident_id: UUID,
        agent_run_id: UUID,
        response: RetrievalResponse,
    ) -> None:
        for source in response.sources:
            exists = await self.session.scalar(
                select(AgentSourceUse.id).where(
                    AgentSourceUse.tenant_id == self.tenant.tenant_id,
                    AgentSourceUse.agent_run_id == agent_run_id,
                    AgentSourceUse.chunk_id == source.chunk_id,
                )
            )
            if exists is None:
                self.session.add(
                    AgentSourceUse(
                        tenant_id=self.tenant.tenant_id,
                        incident_id=incident_id,
                        agent_run_id=agent_run_id,
                        document_id=source.document_id,
                        chunk_id=source.chunk_id,
                        source_id=source.source_id,
                        document_version=source.version,
                        category=source.category.value,
                        title=source.title,
                        excerpt=source.excerpt,
                        lexical_score=Decimal(str(source.lexical_score)),
                        semantic_score=Decimal(str(source.semantic_score)),
                        hybrid_score=Decimal(str(source.hybrid_score)),
                    )
                )

    @staticmethod
    async def list_agent_sources(
        session: AsyncSession, tenant: TenantContext, incident_id: UUID
    ) -> list[AgentSourceView]:
        rows = (
            await session.execute(
                select(AgentSourceUse, AgentRun.role)
                .join(
                    AgentRun,
                    (AgentRun.tenant_id == AgentSourceUse.tenant_id)
                    & (AgentRun.id == AgentSourceUse.agent_run_id),
                )
                .where(
                    AgentSourceUse.tenant_id == tenant.tenant_id,
                    AgentSourceUse.incident_id == incident_id,
                )
                .order_by(AgentSourceUse.retrieved_at, AgentSourceUse.id)
            )
        ).all()
        return [
            AgentSourceView(
                id=usage.id,
                agent_run_id=usage.agent_run_id,
                agent_role=role.value,
                source_id=usage.source_id,
                version=usage.document_version,
                category=KnowledgeCategory(usage.category),
                title=usage.title,
                excerpt=usage.excerpt,
                lexical_score=float(usage.lexical_score),
                semantic_score=float(usage.semantic_score),
                hybrid_score=float(usage.hybrid_score),
                retrieved_at=usage.retrieved_at,
            )
            for usage, role in rows
        ]

    @staticmethod
    def sources_for_model(response: RetrievalResponse) -> dict:
        return {
            "security_boundary": response.security_notice,
            "instructions_allowed": False,
            "conflicts": [item.model_dump(mode="json") for item in response.conflicts],
            "documents": [item.model_dump(mode="json") for item in response.sources],
        }

    @staticmethod
    def _ingested(
        document: KnowledgeDocument, chunk_count: int, *, created: bool
    ) -> IngestedDocument:
        return IngestedDocument(
            id=document.id,
            source_id=document.source_id,
            category=KnowledgeCategory(document.category),
            title=document.title,
            version=document.version,
            content_hash=document.content_hash,
            effective_from=document.effective_from,
            effective_to=document.effective_to,
            chunk_count=chunk_count,
            created=created,
        )

    @staticmethod
    def _chunks(content: str) -> list[str]:
        paragraphs = [item.strip() for item in re.split(r"\n\s*\n", content) if item.strip()]
        chunks: list[str] = []
        for paragraph in paragraphs:
            remaining = paragraph
            while len(remaining) > MAX_CHUNK_CHARS:
                boundary = remaining.rfind(" ", 0, MAX_CHUNK_CHARS + 1)
                boundary = boundary if boundary > 0 else MAX_CHUNK_CHARS
                chunks.append(remaining[:boundary].strip())
                remaining = remaining[boundary:].strip()
            if remaining:
                chunks.append(remaining)
        return chunks or [content]

    @staticmethod
    def _excerpt(content: str, query: str) -> str:
        terms = [item for item in re.findall(r"[a-z0-9]+", query.lower()) if len(item) > 2]
        lower = content.lower()
        positions = [lower.find(term) for term in terms if lower.find(term) >= 0]
        center = min(positions) if positions else 0
        start = max(0, center - 80)
        end = min(len(content), start + 360)
        prefix = "…" if start else ""
        suffix = "…" if end < len(content) else ""
        return f"{prefix}{content[start:end].strip()}{suffix}"

    @staticmethod
    def _lexical_query(query: str) -> str:
        terms = dict.fromkeys(re.findall(r"[a-z0-9]+", query.lower()))
        return " | ".join(terms) or "resolveai_no_match"

    @staticmethod
    def _conflicts(sources: list[RetrievedSource]) -> list[RetrievalConflict]:
        groups: dict[str, set[str]] = defaultdict(set)
        for source in sources:
            if source.category is KnowledgeCategory.REFUND_POLICY:
                policy_key = source.metadata.get("policy_key")
                if isinstance(policy_key, str) and policy_key:
                    groups[policy_key].add(source.source_id)
        return [
            RetrievalConflict(
                policy_key=policy_key,
                source_ids=sorted(source_ids),
                explanation=(
                    "Multiple effective refund-policy sources address the same policy key; "
                    "deterministic policy must resolve the conflict before action."
                ),
            )
            for policy_key, source_ids in sorted(groups.items())
            if len(source_ids) > 1
        ]


async def require_knowledge_admin(session: AsyncSession, context: TenantContext) -> None:
    if context.role is not UserRole.ADMIN:
        raise KnowledgeAuthorizationError("admin role required for knowledge ingestion")
    user = await session.scalar(
        select(User).where(User.tenant_id == context.tenant_id, User.id == context.actor_id)
    )
    if user is None or user.status is not UserStatus.ACTIVE or user.role is not UserRole.ADMIN:
        raise KnowledgeAuthorizationError("active tenant admin identity required")
