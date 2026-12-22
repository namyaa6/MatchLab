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
