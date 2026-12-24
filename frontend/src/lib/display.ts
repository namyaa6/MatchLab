/** Display-only casing for known tools. Stored values stay lowercase; unknown names are shown as they are. */
const NAMES: Record<string, string> = {
  pytorch: "PyTorch", tensorflow: "TensorFlow", keras: "Keras", "scikit-learn": "scikit-learn", lightgbm: "LightGBM",
  xgboost: "XGBoost", fastapi: "FastAPI", "node.js": "Node.js", "next.js": "Next.js", react: "React", django: "Django",
  flask: "Flask", "hugging face": "Hugging Face", "hugging face transformers": "Hugging Face Transformers",
  python: "Python", sql: "SQL", javascript: "JavaScript", typescript: "TypeScript", java: "Java", "c++": "C++", go: "Go",
  rust: "Rust", docker: "Docker", kubernetes: "Kubernetes", git: "Git", aws: "AWS", postgresql: "PostgreSQL", mysql: "MySQL",
  sqlite: "SQLite", numpy: "NumPy", pandas: "pandas", opencv: "OpenCV", nlp: "NLP", llm: "LLM", rag: "RAG", bm25: "BM25",
  "tf-idf": "TF-IDF", onnx: "ONNX", "onnx runtime": "ONNX Runtime", "machine learning": "Machine learning",
  "deep learning": "Deep learning", "computer vision": "Computer vision", "fine-tuning": "Fine-tuning",
  css: "CSS", html: "HTML", mongodb: "MongoDB", "rest api": "REST API", "rest apis": "REST APIs", linux: "Linux", spark: "Spark",
  express: "Express", "express.js": "Express.js",
  "github actions": "GitHub Actions", "tesseract ocr": "Tesseract OCR", "reciprocal rank fusion": "Reciprocal rank fusion",
};

/** The server's alias data is the source of truth for casing; this merges it over the built-in fallback list. */
export function setDisplayNames(map: Record<string, string>): void {
  for (const [k, v] of Object.entries(map)) NAMES[k.toLowerCase()] = v;
}

export function displayName(skill: string): string {
  return NAMES[skill.trim().toLowerCase()] ?? skill;
}

export const displayList = (skills: string[]): string => skills.map(displayName).join(", ");

/** "any_of:c|c++|java" or "Any one of c, c++" -> readable. Plain names go through displayName. */
export function displayRequirement(label: string): string {
  const m = label.match(/^Any one of (.+)$/);
  return m ? `Any one of ${m[1].split(/,\s*/).map(displayName).join(", ")}` : displayName(label);
}

/** Uploaded profiles keep the spelling of the resume they came from; sample profiles store lowercase names. */
export const keepsOwnSpelling = (candidateId: string | undefined): boolean => !!candidateId && candidateId.startsWith("upload_");

/** Evidence lines built from stored skill names ("Skills used: python, gemini api", "Skills list: sqlite (...)") shown with proper
 *  names. Display only: bullets and everything else pass through unchanged, and the stored text is never altered. */
export function displaySnippet(text: string, candidateId?: string): string {
  if (keepsOwnSpelling(candidateId)) return text;
  const used = text.match(/^(Skills used: )(.+)$/s);
  if (used) return used[1] + used[2].split(/,\s*/).map(displayName).join(", ");
  const listed = text.match(/^(Skills list: )([^(]+?)( \(.*)$/s);
  if (listed) return listed[1] + displayName(listed[2]) + listed[3];
  return text;
}
