import json
import logging
import asyncio
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from app.api import deps
from app.core.config import settings
from app.core.qdrant_client import qdrant_client
from app.workers.tasks import get_embedding
from app.schemas import ChatQuery

router = APIRouter()
logger = logging.getLogger(__name__)

async def stream_llm_response(prompt: str, citations: list, query: str):
    """
    Asynchronous generator that communicates with LLM and streams response tokens,
    followed by citation sources.
    """
    try:
        # 1. OpenAI Stream
        if settings.LLM_PROVIDER == "openai" and settings.OPENAI_API_KEY:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=settings.OPENAI_API_KEY)
            
            response = await client.chat.completions.create(
                model=settings.LLM_MODEL,
                messages=[
                    {"role": "system", "content": "You are a helpful assistant answering queries based strictly on provided context."},
                    {"role": "user", "content": prompt}
                ],
                stream=True
            )
            
            # Yield citation links first so frontend can prepare them
            yield f"data: {json.dumps({'citations': citations})}\n\n"
            await asyncio.sleep(0.01)

            async for chunk in response:
                content = chunk.choices[0].delta.content
                if content:
                    yield f"data: {json.dumps({'text': content})}\n\n"
                    await asyncio.sleep(0.01)
                    
            yield "data: [DONE]\n\n"
            return

        # 2. Ollama Stream
        elif settings.LLM_PROVIDER == "ollama":
            import httpx
            
            # Yield citations metadata
            yield f"data: {json.dumps({'citations': citations})}\n\n"
            await asyncio.sleep(0.01)

            async with httpx.AsyncClient() as client:
                # We send the request to Ollama generate endpoint
                async with client.stream(
                    "POST",
                    f"{settings.OLLAMA_URL}/api/generate",
                    json={
                        "model": settings.LLM_MODEL,
                        "prompt": prompt,
                        "stream": True
                    },
                    timeout=30.0
                ) as response:
                    if response.status_code == 200:
                        async for line in response.aiter_lines():
                            if line:
                                try:
                                    data = json.loads(line)
                                    token = data.get("response", "")
                                    yield f"data: {json.dumps({'text': token})}\n\n"
                                    await asyncio.sleep(0.005)
                                except Exception:
                                    pass
                        yield "data: [DONE]\n\n"
                        return
                    else:
                        logger.warning(f"Ollama returned error code {response.status_code}. Falling back to mock stream.")

    except Exception as e:
        logger.error(f"Error during streaming from LLM provider: {e}. Falling back to mock stream.")

    # 3. Offline/Mock Fallback Stream
    # Generates a friendly, detailed RAG response containing the context snippets
    yield f"data: {json.dumps({'citations': citations})}\n\n"
    await asyncio.sleep(0.1)
    
    response_text = f"### [Local Offline Mode] RAG Context Analysis\n\n"
    if not citations:
        response_text += "No relevant document chunks were found for this workspace. Please upload documents first.\n\n"
        response_text += f"You queried: **\"{query}\"**"
    else:
        response_text += f"I found **{len(citations)}** relevant context snippet(s) in your workspace documents to answer: \"*{query}*\".\n\n"
        response_text += "Here is the consolidated context from your files:\n"
        for i, cit in enumerate(citations):
            snippet_cleaned = cit['text_snippet'].replace('\n', ' ')[:120] + "..."
            response_text += f"- **Source {i+1}** ({cit['filename']}): \"*{snippet_cleaned}*\"\n"
        response_text += "\n*(Since no active LLM provider [Ollama/OpenAI] responded, this is a local preview of the context matched exclusively for your tenant.)*"

    # Stream out the text character by character for realistic simulation
    words = response_text.split(" ")
    for word in words:
        yield f"data: {json.dumps({'text': word + ' '})}\n\n"
        await asyncio.sleep(0.04)
        
    yield "data: [DONE]\n\n"

@router.post("/query")
def chat_query(
    query_in: ChatQuery,
    db: Session = Depends(deps.get_db),
    tenant_id: str = Depends(deps.get_current_tenant_id)
):
    citations = []
    context_str = ""

    # Generate query embedding
    q_vector = get_embedding(query_in.message)

    # Search in Qdrant with tenant filter
    if qdrant_client:
        try:
            from qdrant_client.http import models as qmodels
            
            # MUST enforce tenant_id match in Qdrant points payload
            tenant_filter = qmodels.Filter(
                must=[
                    qmodels.FieldCondition(
                        key="tenant_id",
                        match=qmodels.MatchValue(value=tenant_id)
                    )
                ]
            )

            search_results = qdrant_client.search(
                collection_name="tenant_documents",
                query_vector=q_vector,
                query_filter=tenant_filter,
                limit=4
            )

            # Compile context and citations
            for res in search_results:
                payload = res.payload
                text = payload.get("text", "")
                filename = payload.get("filename", "Unknown")
                doc_id = payload.get("document_id", "")
                
                context_str += f"\n---\nSource file: {filename}\n{text}\n---\n"
                
                citations.append({
                    "document_id": doc_id,
                    "filename": filename,
                    "text_snippet": text[:150] + "..." if len(text) > 150 else text
                })
                
            logger.info(f"Retrieved {len(search_results)} points for query under tenant {tenant_id}")
        except Exception as e:
            logger.error(f"Qdrant search failed: {e}")
    else:
        logger.warning("Qdrant client offline. No vectors retrieved.")

    # Build prompt
    prompt = (
        f"You are a helpful assistant. Use the following context retrieved from the user's workspace documents "
        f"to answer the question. If you do not know the answer or if the context doesn't mention it, "
        f"respond that you do not have that information based on the documents.\n\n"
        f"Context:\n{context_str}\n"
        f"Question: {query_in.message}\n"
        f"Answer:"
    )

    # Return stream
    return StreamingResponse(
        stream_llm_response(prompt, citations, query_in.message),
        media_type="text/event-stream"
    )
