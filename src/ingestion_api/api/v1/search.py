from functools import lru_cache
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession

from ingestion_api.api.dependencies.auth import require_role
from ingestion_api.api.dependencies.quota import require_quota
from ingestion_api.api.dependencies.quota_policies import SEARCH_QUOTA
from ingestion_api.api.dependencies.rate_limit import require_rate_limit
from ingestion_api.api.dependencies.rate_limit_policies import SEARCH_RATE_LIMIT
from ingestion_api.core.config import settings
from ingestion_api.core.database import get_db
from ingestion_api.domain.search.router import SearchRouter
from ingestion_api.domain.search.schemas import SearchRequest, SearchResponse
from ingestion_api.domain.search.strategies.keyword import KeywordSearchStrategy
from ingestion_api.domain.search.strategies.natural_language import (
    NaturalLanguageSearchStrategy,
)
from ingestion_api.domain.search.strategies.text import TextSearchStrategy
from ingestion_api.domain.users.enums import UserRole
from ingestion_api.llm.agents.query_planner import QueryPlannerAgent
from ingestion_api.llm.agents.synthesis import SynthesisAgent
from ingestion_api.llm.agents.temporal import TemporalAgent
from ingestion_api.llm.embeddings.sentence_transformer import (
    SentenceTransformerEmbeddingService,
)
from ingestion_api.llm.providers.openai import OpenAILLMProvider
from ingestion_api.retrieval.cross_encoder_reranker import CrossEncoderReranker
from ingestion_api.retrieval.hybrid import HybridRetriever
from ingestion_api.retrieval.lexical import LexicalRetriever
from ingestion_api.retrieval.vector import VectorRetriever

DatabaseSession = Annotated[AsyncSession, Depends(get_db)]


@lru_cache
def get_embedding_service():
    return SentenceTransformerEmbeddingService(model_name=settings.embedding_model)


@lru_cache
def get_llm_provider():
    return OpenAILLMProvider(api_key=settings.openai_api_key, model=settings.llm_model)


def get_search_router(
    session: DatabaseSession,
):
    retriever = LexicalRetriever(session)

    embedding_service = get_embedding_service()

    vector = VectorRetriever(session, embedding_service=embedding_service)

    reranker = CrossEncoderReranker(settings.reranker_model) if settings.reranker_model.strip() else None
    hybrid = HybridRetriever(lexical_retriever=retriever, vector_retriever=vector, reranker=reranker)

    llm_provider = get_llm_provider()

    query_planner = QueryPlannerAgent(llm_provider)

    synthesize_agent = SynthesisAgent(llm_provider)

    temporal_agent = TemporalAgent(llm_provider)

    return SearchRouter(
        keyword_strategy=KeywordSearchStrategy(retriever),
        text_strategy=TextSearchStrategy(retriever),
        natural_language_strategy=NaturalLanguageSearchStrategy(
            query_planner, hybrid, synthesize_agent, temporal_agent
        ),
    )


SearchRouterDependency = Annotated[SearchRouter, Depends(get_search_router)]

router = APIRouter(
    prefix="/search",
    tags=["search"],
    dependencies=[
        Depends(require_role(UserRole.USER, UserRole.ADMIN)),
        Depends(require_rate_limit(SEARCH_RATE_LIMIT)),
        Depends(require_quota(SEARCH_QUOTA)),
    ],
)


@router.post("", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    search_router: SearchRouterDependency,
    session: DatabaseSession,
):
    return await search_router.search(request, session)
