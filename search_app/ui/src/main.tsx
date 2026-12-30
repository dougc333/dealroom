import { Component } from 'react'
import type { ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import Agent from './Agent'
import App from './App'
import Benchmarks from './Benchmarks'
import Bm25 from './Bm25'
import Boxes from './Boxes'
import Compare from './Compare'
import CragHyde from './CragHyde'
import Excel from './Excel'
import Extraction from './Extraction'
import Failures from './Failures'
import Guardrail from './Guardrail'
import Questions from './Questions'
import Results from './Results'
import Rooms from './Rooms'
import Sheets from './Sheets'
import Tryout from './TryIt'
import './styles.css'

const PAGES: Record<string, { link: string; title: string; about: ReactNode; page: ReactNode }> = {
  '/agent': { link: 'Agent harness', title: 'Agent harness', about: <>Claude works through <b>media-recap</b> with your search tools. The harness decides the order, the money and what counts as proof, and keeps every step so that you can examine it here.</>, page: <Agent /> },
  '/bm25': { link: 'How BM25 works', title: 'How BM25 works', about: <>Type words, see what the index holds for each one, and watch the score of every passage add up. All numbers come from the real index of <b>media-recap</b>.</>, page: <Bm25 /> },
  '/guardrail': { link: 'Prompt guardrail', title: 'Top-k Prompt Guardrail (Conflicting Passages)', about: <>An <b>LLM / RAG grounding guardrail</b> (structured output schema + prompt policy + deterministic verifier) that stops the model from silently picking one number when retrieved top-k passages disagree.</>, page: <Guardrail /> },
  '/': { link: 'Watch one search', title: 'Data room search', about: <>Watch greedy, beam search and MCTS look for the same answer in the 2,600 files of <b>media-recap</b>. Each may open the same number of short passages.</>, page: <App /> },
  '/results': { link: 'Which search is best?', title: 'Which search is best?', about: <>All setups side by side, on the same questions. The pages after this one show how each of them works.</>, page: <Results /> },
  '/failures': { link: 'Failures and fixes', title: 'Why it fails, and what would fix it', about: <>Every failed question, sorted by cause, with the passages as evidence. Then the fixes, one by one.</>, page: <Failures /> },
  '/questions': { link: 'All questions', title: 'All questions: hops, solved or not, and the rewrite', about: <>Like the issue list of the <b>corporate-ma</b> app, for the 370 questions on <b>media-recap</b>.</>, page: <Questions /> },
  '/try': { link: 'Test a query', title: 'Test a query', about: <>Add words to a question and see at which place the right passage lands. Real BM25 on the 186,769 passages of <b>media-recap</b>.</>, page: <Tryout /> },
  '/bm25-models': { link: 'BM25 + models', title: 'BM25 with model boxes', about: <>Switch the embedding, the reranker and the answering model on or off, and see which questions move. All model results are saved, so nothing is run again.</>, page: <Boxes method="bm25" /> },
  '/crag': { link: 'BM25 + CRAG + HyDE', title: 'BM25 + CRAG + HyDE (“Other words” fixes)', about: <>Detect low-confidence BM25 retrieval at runtime, trigger <b>CRAG query rewrite</b> and <b>HyDE expansion</b>, and abstain to ask the user to reformulate when nothing matches.</>, page: <CragHyde /> },
  '/beam-models': { link: 'Beam search + models', title: 'Beam search with model boxes', about: <>Switch each model box on or off and see which questions move. All model results are saved, so nothing is run again.</>, page: <Boxes method="beam" /> },
  '/mcts-models': { link: 'MCTS + models', title: 'MCTS with model boxes', about: <>Switch each model box on or off and see which questions move. All model results are saved, so nothing is run again.</>, page: <Boxes method="mcts" /> },
  '/xlsx': { link: 'Excel search', title: 'Excel search', about: <>The 5 Excel tools (<b>S5, S2, S1, S4, S3</b>) on the 5 Excel issues from <b>corporate-ma/task.json</b>. Stepping through the dropdown automatically switches the active tool radio button.</>, page: <Sheets /> },
  '/excel': { link: 'Excel tools test', title: 'Do the 5 Excel tools help?', about: <>Before and after adding the Excel tools from <b>corporate-ma</b> to the search on <b>media-recap</b>. BM25 only: no semantic search and no reranker.</>, page: <Excel /> },
  '/extraction': { link: 'Word and PowerPoint', title: 'Is all the text read from Word and PowerPoint?', about: <>Different tools read the same files. Every word is checked against what is really stored in the file.</>, page: <Extraction /> },
  '/rooms': { link: 'Other rooms', title: 'Does it work in every room?', about: <>The same test in all large data rooms, because a result from one room doesn’t prove it for the others.</>, page: <Rooms /> },
  '/benchmarks': { link: 'FineTuning', title: 'Which models are best, and should we fine-tune?', about: <>Embedding models and rerankers from Hugging Face, run on your Colab GPU with the same 370 questions.</>, page: <Benchmarks /> },
  '/compare': { link: 'Compare search systems', title: 'Compare search systems', about: <>The same questions with known answers for every system and model, on the 2,600 files of <b>media-recap</b>.</>, page: <Compare /> },
}
/** If one page breaks, say so instead of showing an empty screen. */
class Safe extends Component<{ children: ReactNode }, { bad: string }> {
  state = { bad: '' }
  static getDerivedStateFromError(e: Error) { return { bad: e.message || 'Unknown error' } }
  render() { return this.state.bad ? <p className="note bad" role="alert">This page hit an error. Restart the server and reload. If it stays, send Claude this text: {this.state.bad}</p> : this.props.children }
}
const isLocal = location.hostname === '127.0.0.1' || location.hostname === 'localhost'
const MOVED: Record<string, string> = { '/pipeline': '/bm25-models', '/beam': '/beam-models', '/mcts': '/mcts-models', ...(!isLocal ? { '/agent': '/' } : {}) } // removed tabs; hide local-only /agent on Vercel
if (MOVED[location.pathname]) history.replaceState(null, '', MOVED[location.pathname])
const navEntries = Object.entries(PAGES).filter(([to]) => isLocal || to !== '/agent')
const here = PAGES[location.pathname] && (isLocal || location.pathname !== '/agent') ? location.pathname : '/', p = PAGES[here]
document.title = p.title
createRoot(document.getElementById('root')!).render(<main>
  <nav aria-label="Pages">{navEntries.map(([to, x]) => <a key={to} href={to} aria-current={to === here ? 'page' : undefined}>{x.link}</a>)}</nav>
  <header><h1>{p.title}</h1><p>{p.about}</p></header>
  <Safe>{p.page}</Safe>
</main>)
