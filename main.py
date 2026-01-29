"""
RAG Agent with Excel Logging (Improved)
- Enforced citations format: [S1], [S2]...
- Handles empty retrieval gracefully
- Doesn't pollute your main vector store with conversation Q/A
"""

import os
from datetime import datetime

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment

from langchain_ollama.llms import OllamaLLM
from langchain_core.prompts import ChatPromptTemplate

from vectortxt import retriever


# -------------------------
# Configuration
# -------------------------
LLM_MODEL = "deepseek-r1:8b"
EXCEL_LOG_FILE = "conversation_log.xlsx"
MAX_HISTORY = 5


# -------------------------
# LLM + Prompt
# -------------------------
model = OllamaLLM(model=LLM_MODEL)

template = """
You are an expert assistant for a restaurant knowledge base.

You will be given:
1) Context snippets labeled [S1], [S2], ... from a database
2) Recent conversation history (may be empty)
3) A user question

Rules:
- Use ONLY the provided context to answer factual questions.
- If the context is insufficient, say: "I don't have that information in the database."
- Every factual sentence must end with at least one citation like [S1] or [S2].
- Do NOT invent prices, calories, ingredients, dates, or policies not present in context.
- Keep the response concise and helpful.

Context:
{context}

Conversation History:
{conversation_history}

User Question:
{question}

Answer:
"""

prompt = ChatPromptTemplate.from_template(template)
chain = prompt | model


# -------------------------
# Conversation history (local memory only)
# -------------------------
conversation_history = []
query_count = 0


# -------------------------
# Excel logging
# -------------------------
def initialize_excel():
    if not os.path.exists(EXCEL_LOG_FILE):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "Conversations"

        headers = ["Timestamp", "Question", "Answer", "Sources Count", "Sources Used", "Query Number"]
        header_fill = PatternFill(start_color="366092", end_color="366092", fill_type="solid")
        header_font = Font(bold=True, color="FFFFFF", size=12)

        for col_num, header in enumerate(headers, 1):
            cell = ws.cell(row=1, column=col_num)
            cell.value = header
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

        ws.column_dimensions['A'].width = 20
        ws.column_dimensions['B'].width = 50
        ws.column_dimensions['C'].width = 80
        ws.column_dimensions['D'].width = 15
        ws.column_dimensions['E'].width = 40
        ws.column_dimensions['F'].width = 12

        wb.save(EXCEL_LOG_FILE)
        print(f"✅ Created Excel log: {EXCEL_LOG_FILE}")
    else:
        print(f"✅ Using existing Excel log: {EXCEL_LOG_FILE}")


def log_to_excel(timestamp, question, answer, sources_count, sources_list, query_num):
    try:
        wb = openpyxl.load_workbook(EXCEL_LOG_FILE)
        ws = wb["Conversations"]
        next_row = ws.max_row + 1

        sources_str = ", ".join(sources_list) if sources_list else "None"

        ws.cell(row=next_row, column=1, value=timestamp)
        ws.cell(row=next_row, column=2, value=question)
        ws.cell(row=next_row, column=3, value=answer)
        ws.cell(row=next_row, column=4, value=sources_count)
        ws.cell(row=next_row, column=5, value=sources_str)
        ws.cell(row=next_row, column=6, value=query_num)

        ws.cell(row=next_row, column=2).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row=next_row, column=3).alignment = Alignment(wrap_text=True, vertical="top")
        ws.cell(row=next_row, column=5).alignment = Alignment(wrap_text=True, vertical="top")

        if next_row % 2 == 0:
            fill = PatternFill(start_color="F2F2F2", end_color="F2F2F2", fill_type="solid")
            for col in range(1, 7):
                ws.cell(row=next_row, column=col).fill = fill

        wb.save(EXCEL_LOG_FILE)
        return True
    except Exception as e:
        print(f"⚠️  Excel logging error: {e}")
        return False


def export_conversation_summary():
    try:
        wb = openpyxl.load_workbook(EXCEL_LOG_FILE)

        if "Summary" not in wb.sheetnames:
            ws_summary = wb.create_sheet("Summary", 0)
        else:
            ws_summary = wb["Summary"]
            for row in ws_summary.iter_rows():
                for cell in row:
                    cell.value = None

        ws_data = wb["Conversations"]
        total_queries = ws_data.max_row - 1

        ws_summary['A1'] = "Conversation Statistics"
        ws_summary['A1'].font = Font(bold=True, size=14)

        ws_summary['A3'] = "Total Queries:"
        ws_summary['B3'] = max(total_queries, 0)

        ws_summary['A4'] = "Last Updated:"
        ws_summary['B4'] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

        if total_queries > 0:
            sources_col = [ws_data.cell(row=i, column=4).value for i in range(2, ws_data.max_row + 1)]
            vals = [v for v in sources_col if isinstance(v, (int, float))]
            avg_sources = (sum(vals) / len(vals)) if vals else 0

            ws_summary['A5'] = "Avg Sources per Query:"
            ws_summary['B5'] = round(avg_sources, 2)

            ws_summary['A7'] = "Recent Questions:"
            ws_summary['A7'].font = Font(bold=True, size=12)

            recent_questions = []
            start = max(2, ws_data.max_row - 4)
            for row in range(start, ws_data.max_row + 1):
                q = ws_data.cell(row=row, column=2).value
                t = ws_data.cell(row=row, column=1).value
                if q:
                    recent_questions.append(f"{t}: {q}")

            for i, q in enumerate(recent_questions[:5], start=8):
                ws_summary[f'A{i}'] = q
                ws_summary[f'A{i}'].alignment = Alignment(wrap_text=True)

        wb.save(EXCEL_LOG_FILE)
        print("✅ Summary updated")
    except Exception as e:
        print(f"⚠️  Summary error: {e}")


# -------------------------
# Formatting utilities
# -------------------------
def format_conversation_history():
    if not conversation_history:
        return "No previous conversation."

    items = conversation_history[-MAX_HISTORY:]
    lines = []
    for it in items:
        lines.append(f"Q: {it['question']}")
        lines.append(f"A: {it['answer'][:200]}")
    return "\n".join(lines)


def format_retrieved_docs(docs):
    if not docs:
        return "NO_CONTEXT_FOUND"

    blocks = []
    for i, doc in enumerate(docs, 1):
        src_pdf = doc.metadata.get("source_pdf", "UnknownPDF")
        page = doc.metadata.get("page", "NA")
        src = doc.metadata.get("source", "UnknownSource")
        blocks.append(
            f"[S{i}] source_pdf={src_pdf}; page={page}; source_file={src}\n{doc.page_content}"
        )
    return "\n\n".join(blocks)


def get_sources_list(docs):
    sources = set()
    for d in docs:
        sp = d.metadata.get("source_pdf")
        if sp:
            sources.add(sp)
        else:
            sources.add(d.metadata.get("source", "Unknown"))
    return sorted(list(sources))


# -------------------------
# Main loop
# -------------------------
def main():
    global query_count

    initialize_excel()

    print("\n" + "=" * 70)
    print("🤖 RAG Assistant (with Excel logging + enforced citations)")
    print("=" * 70)
    print("Commands: 'q'=quit, 'history'=show history, 'export'=export summary")
    print("=" * 70)

    while True:
        try:
            print("\n" + "-" * 70)
            question = input("🤔 Your question: ").strip()

            if not question:
                print("⚠️  Please enter a question.")
                continue

            if question.lower() in {"q", "quit", "exit"}:
                export_conversation_summary()
                print(f"\n📁 Log saved: {os.path.abspath(EXCEL_LOG_FILE)}")
                print("👋 Goodbye!\n")
                break

            if question.lower() == "history":
                if not conversation_history:
                    print("\n📜 No history yet.")
                else:
                    print("\n📜 Recent history:")
                    for i, item in enumerate(conversation_history[-10:], 1):
                        print(f"\n{i}. Q: {item['question']}")
                        print(f"   A: {item['answer'][:120]}...")
                continue

            if question.lower() == "export":
                export_conversation_summary()
                print(f"✅ Exported to: {os.path.abspath(EXCEL_LOG_FILE)}")
                continue

            print("\n🔍 Retrieving...")
            retrieved_docs = retriever.invoke(question)
            sources_list = get_sources_list(retrieved_docs) if retrieved_docs else []

            if retrieved_docs:
                print(f"📚 Found {len(retrieved_docs)} snippets from: {', '.join(sources_list[:3])}")
            else:
                print("⚠️  No relevant context found in DB.")

            context = format_retrieved_docs(retrieved_docs)
            conv_history = format_conversation_history()

            print("\n🤖 Generating answer...\n")
            result = chain.invoke({
                "context": context,
                "conversation_history": conv_history,
                "question": question
            })

            print("-" * 70)
            print("Answer:")
            print("-" * 70)
            print(result)
            print("-" * 70)

            query_count += 1
            timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

            print("\n💾 Logging...", end=" ")
            ok = log_to_excel(timestamp, question, result, len(retrieved_docs) if retrieved_docs else 0, sources_list, query_count)
            print("✅" if ok else "⚠️")

            conversation_history.append({
                "question": question,
                "answer": result,
                "timestamp": timestamp
            })

            if query_count % 5 == 0:
                export_conversation_summary()

        except KeyboardInterrupt:
            export_conversation_summary()
            print(f"\n📁 Log saved: {os.path.abspath(EXCEL_LOG_FILE)}")
            print("👋 Goodbye!\n")
            break
        except Exception as e:
            print(f"\n❌ Error: {e}")
            print("Try again or type 'q' to quit.\n")


if __name__ == "__main__":
    main()
