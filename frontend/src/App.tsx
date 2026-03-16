import { ChangeEvent, useEffect, useRef, useState } from "react";
import { streamJsonSse } from "./lib/sse";

type Category =
  | "blazer"
  | "shirt"
  | "trousers"
  | "shoes"
  | "dress"
  | "saree"
  | "lehenga"
  | "kurta"
  | "bag"
  | "accessories";

type Product = {
  name: string;
  brand: string;
  price: number;
  description: string;
  product_url: string;
  image_url: string;
  category: Category;
};

type SearchPlan = {
  categories: Array<{
    category: Category;
    search_hint: string;
    priority: "primary";
  }>;
  reasoning: string;
};

type LookOption = {
  look_id: string;
  selected: Record<Category, Product>;
  score: number;
  reasoning: string;
};

type EditorialBlock = {
  type: "text" | "image";
  content: string;
  mime_type?: string | null;
};

type PhotoPayload = {
  base64: string;
  mimeType: string;
};

type ThinkingStep = {
  id: string;
  label: string;
};

type WorkspaceStage = "brief" | "thinking" | "results" | "editorial";

const CATEGORY_OPTIONS: Category[] = [
  "blazer",
  "shirt",
  "trousers",
  "shoes",
  "bag",
  "accessories"
];

const WORKSPACE_STAGES: Array<{
  id: WorkspaceStage;
  label: string;
  description: string;
}> = [
  {
    id: "brief",
    label: "Your Brief",
    description: "Photo, occasion, pieces, brands, and style notes."
  },
  {
    id: "thinking",
    label: "Finding Looks",
    description: "Pulling pieces and shaping three outfit directions."
  },
  {
    id: "results",
    label: "Choose a Look",
    description: "Compare suggested looks and pick one to refine."
  },
  {
    id: "editorial",
    label: "Refine & Preview",
    description: "Swap pieces and refresh your preview."
  }
];

const API_BASE_URL = import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

const currency = new Intl.NumberFormat("en-IN", {
  style: "currency",
  currency: "INR",
  maximumFractionDigits: 0
});

/* ── Reusable Tailwind class groups ── */

const glass =
  "rounded-4xl border border-white/75 bg-white/55 shadow-panel backdrop-blur-[18px]";

const innerGlass =
  "rounded-2xl border border-white/75 bg-white/70 shadow-glass backdrop-blur-[10px] p-4";

const kicker =
  "mb-1 text-[0.7rem] font-bold uppercase tracking-[0.22em] text-accent";

const heading = "m-0 font-serif font-bold tracking-tight";

const muted = "m-0 text-[0.92rem] leading-relaxed text-muted";

const primaryBtn =
  "inline-flex items-center justify-center rounded-full bg-ink px-5 py-3 text-sm font-semibold text-white transition-all hover:bg-accent-deep hover:-translate-y-0.5 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:translate-y-0";

const secondaryBtn =
  "inline-flex items-center justify-center rounded-full border border-black/10 bg-white/80 px-5 py-3 text-sm font-semibold text-ink shadow-glass transition-all hover:border-accent/30 hover:-translate-y-0.5 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:translate-y-0";

const inputStyle =
  "w-full rounded-2xl border border-black/10 bg-white/80 px-4 py-3.5 text-ink outline-none shadow-[inset_0_1px_0_rgba(255,255,255,0.65)] transition-all focus:border-accent/35 focus:ring-4 focus:ring-accent/10";

const chipBase =
  "rounded-full border border-black/10 bg-white/80 px-4 py-2.5 text-[0.92rem] font-medium shadow-sm cursor-pointer transition-all hover:-translate-y-0.5";

const chipActive =
  "border-accent/40 bg-accent/10 text-accent-deep shadow-[0_10px_22px_rgba(184,100,54,0.12)]";

const pill =
  "inline-flex items-center rounded-full border border-white/80 bg-white/70 px-4 py-2 text-sm font-medium shadow-glass backdrop-blur-sm transition-all hover:-translate-y-0.5";

/* ── Helpers ── */

function formatStepLabel(step: string): string {
  const map: Record<string, string> = {
    "Validating styling brief": "Saving your brief",
    "Loading Snitch catalog products": "Choosing pieces",
    "Matching the top three looks": "Building three looks",
    "Generating the current editorial view": "Creating your preview",
    "Refreshing the editorial after the swap": "Refreshing your preview"
  };
  return map[step] ?? step;
}

function parseBrands(input: string): string[] {
  return input
    .split(",")
    .map((brand) => brand.trim())
    .filter(Boolean);
}

function cloneSelected(selected: Record<Category, Product>): Record<Category, Product> {
  return Object.fromEntries(Object.entries(selected)) as Record<Category, Product>;
}

function formatLookName(lookId: string): string {
  if (lookId === "custom") {
    return "Your mix";
  }
  const [prefix, number] = lookId.split("_");
  if (prefix === "look" && number) {
    return `Look ${number}`;
  }
  return lookId.replace("_", " ");
}

function getSelectionSignature(selected: Record<Category, Product> | null): string {
  if (!selected) {
    return "";
  }
  return Object.entries(selected)
    .sort(([left], [right]) => left.localeCompare(right))
    .map(([category, product]) => `${category}:${product.product_url}`)
    .join("|");
}

async function readFileAsPhotoPayload(file: File): Promise<PhotoPayload> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = () => reject(new Error("The uploaded photo could not be read."));
    reader.onload = () => {
      if (typeof reader.result !== "string") {
        reject(new Error("The uploaded photo could not be read."));
        return;
      }
      const [header, base64] = reader.result.split(",", 2);
      const mimeMatch = header.match(/^data:(.+);base64$/);
      if (!mimeMatch || !base64) {
        reject(new Error("The uploaded photo must be a valid image file."));
        return;
      }
      resolve({
        base64,
        mimeType: mimeMatch[1]
      });
    };
    reader.readAsDataURL(file);
  });
}

export default function App() {
  const [photoFile, setPhotoFile] = useState<File | null>(null);
  const [photoPreview, setPhotoPreview] = useState<string>("");
  const [photoBase64, setPhotoBase64] = useState("");
  const [photoMimeType, setPhotoMimeType] = useState("");
  const [occasion, setOccasion] = useState("");
  const [selectedCategories, setSelectedCategories] = useState<Category[]>([]);
  const [preferredBrandsText, setPreferredBrandsText] = useState("");
  const [styleGuidance, setStyleGuidance] = useState("");
  const [searchPlan, setSearchPlan] = useState<SearchPlan | null>(null);
  const [productsByCategory, setProductsByCategory] = useState<Record<string, Product[]>>({});
  const [looks, setLooks] = useState<LookOption[]>([]);
  const [currentSelected, setCurrentSelected] = useState<Record<Category, Product> | null>(null);
  const [currentLookId, setCurrentLookId] = useState<string>("");
  const [currentReasoning, setCurrentReasoning] = useState("");
  const [baseLookReasoning, setBaseLookReasoning] = useState("");
  const [editorialBlocks, setEditorialBlocks] = useState<EditorialBlock[]>([]);
  const [renderedSelectionSignature, setRenderedSelectionSignature] = useState("");
  const [thinkingSteps, setThinkingSteps] = useState<ThinkingStep[]>([]);
  const [error, setError] = useState("");
  const [isStyling, setIsStyling] = useState(false);
  const [isEditorialLoading, setIsEditorialLoading] = useState(false);
  const [activeStage, setActiveStage] = useState<WorkspaceStage>("brief");

  const previewUrlRef = useRef<string>("");
  const photoReadRequestRef = useRef(0);
  const fileInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    return () => {
      if (previewUrlRef.current) {
        URL.revokeObjectURL(previewUrlRef.current);
      }
    };
  }, []);

  function pushThinking(label: string) {
    setThinkingSteps((steps) => [
      ...steps,
      { id: `${label}-${Date.now()}-${steps.length}`, label: formatStepLabel(label) }
    ]);
  }

  async function ensurePhotoPayload(): Promise<PhotoPayload> {
    if (!photoFile) {
      throw new Error("Upload one photo before styling.");
    }
    if (photoBase64 && photoMimeType) {
      return { base64: photoBase64, mimeType: photoMimeType };
    }
    const payload = await readFileAsPhotoPayload(photoFile);
    setPhotoBase64(payload.base64);
    setPhotoMimeType(payload.mimeType);
    return payload;
  }

  function onPhotoChange(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0] ?? null;
    setPhotoFile(file);
    photoReadRequestRef.current += 1;
    if (previewUrlRef.current) {
      URL.revokeObjectURL(previewUrlRef.current);
      previewUrlRef.current = "";
    }
    if (!file) {
      setPhotoPreview("");
      setPhotoBase64("");
      setPhotoMimeType("");
      return;
    }
    const preview = URL.createObjectURL(file);
    previewUrlRef.current = preview;
    setPhotoPreview(preview);
    setPhotoBase64("");
    setPhotoMimeType("");

    const requestId = photoReadRequestRef.current;
    void readFileAsPhotoPayload(file)
      .then((payload) => {
        if (photoReadRequestRef.current !== requestId) {
          return;
        }
        setPhotoBase64(payload.base64);
        setPhotoMimeType(payload.mimeType);
      })
      .catch((readError) => {
        if (photoReadRequestRef.current !== requestId) {
          return;
        }
        setPhotoBase64("");
        setPhotoMimeType("");
        setError(readError instanceof Error ? readError.message : "The uploaded photo could not be read.");
      });
  }

  function toggleCategory(category: Category) {
    setSelectedCategories((current) => {
      if (current.includes(category)) {
        return current.filter((item) => item !== category);
      }
      if (current.length >= 5) {
        return current;
      }
      return [...current, category];
    });
  }

  async function handleStyleSubmit() {
    setError("");
    if (!photoFile) {
      setError("Upload one photo before styling.");
      return;
    }
    if (!occasion.trim()) {
      setError("Enter the occasion text.");
      return;
    }
    if (selectedCategories.length < 2 || selectedCategories.length > 5) {
      setError("Select between 2 and 5 categories.");
      return;
    }

    try {
      await ensurePhotoPayload();
    } catch (photoError) {
      setError(photoError instanceof Error ? photoError.message : "The uploaded photo could not be read.");
      return;
    }

    setIsStyling(true);
    setActiveStage("thinking");
    setSearchPlan(null);
    setProductsByCategory({});
    setLooks([]);
    setCurrentSelected(null);
    setCurrentLookId("");
    setCurrentReasoning("");
    setBaseLookReasoning("");
    setEditorialBlocks([]);
    setRenderedSelectionSignature("");
    setThinkingSteps([]);

    let hasLooks = false;

    try {
      await streamJsonSse(
        `${API_BASE_URL}/style`,
        {
          occasion: occasion.trim(),
          user_input: styleGuidance.trim(),
          selected_categories: selectedCategories,
          preferred_brands: parseBrands(preferredBrandsText),
          style_profile: {
            style_guidance: styleGuidance.trim(),
            preferred_brands_text: preferredBrandsText.trim()
          },
          photo_present: Boolean(photoFile)
        },
        (event) => {
          if (event.event === "thinking") {
            const payload = event.data as { step: string };
            pushThinking(payload.step);
          }
          if (event.event === "plan") {
            const payload = event.data as { plan: SearchPlan };
            setSearchPlan(payload.plan);
          }
          if (event.event === "products") {
            const payload = event.data as { products_by_category: Record<string, Product[]> };
            setProductsByCategory(payload.products_by_category);
          }
          if (event.event === "looks") {
            const payload = event.data as { looks: LookOption[] };
            setLooks(payload.looks);
            hasLooks = payload.looks.length === 3;
          }
        }
      );

      if (hasLooks) {
        setActiveStage("results");
      }
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Styling failed.");
      setActiveStage("brief");
    } finally {
      setIsStyling(false);
    }
  }

  async function runEditorial(
    endpoint: "/editorial" | "/regenerate",
    nextSelected: Record<Category, Product>,
    reasoning: string
  ): Promise<boolean> {
    setIsEditorialLoading(true);
    setError("");
    if (endpoint === "/editorial") {
      setEditorialBlocks([]);
    }

    let receivedBlocks = false;

    try {
      const photoPayload = await ensurePhotoPayload();
      await streamJsonSse(
        `${API_BASE_URL}${endpoint}`,
        {
          selected: nextSelected,
          occasion: occasion.trim(),
          style_profile: {
            style_guidance: styleGuidance.trim(),
            preferred_brands_text: preferredBrandsText.trim(),
            photo_base64: photoPayload.base64,
            photo_mime_type: photoPayload.mimeType
          },
          reasoning
        },
        (event) => {
          if (event.event === "thinking") {
            const payload = event.data as { step: string };
            pushThinking(payload.step);
          }
          if (event.event === "editorial") {
            const payload = event.data as { blocks: EditorialBlock[] };
            setEditorialBlocks(payload.blocks);
            receivedBlocks = true;
          }
        }
      );
      if (!receivedBlocks) {
        throw new Error("Editorial generation completed without returning blocks.");
      }
      setRenderedSelectionSignature(getSelectionSignature(nextSelected));
      return receivedBlocks;
    } catch (requestError) {
      setError(requestError instanceof Error ? requestError.message : "Editorial generation failed.");
      return false;
    } finally {
      setIsEditorialLoading(false);
    }
  }

  async function handleLookSelect(look: LookOption) {
    const selected = cloneSelected(look.selected);
    setCurrentSelected(selected);
    setCurrentLookId(look.look_id);
    setCurrentReasoning(look.reasoning);
    setBaseLookReasoning(look.reasoning);
    setActiveStage("editorial");

    await runEditorial("/editorial", selected, look.reasoning);
  }

  function handleSwapSelection(category: Category, product: Product) {
    if (!currentSelected) {
      return;
    }
    if (currentSelected[category]?.product_url === product.product_url) {
      return;
    }
    const nextSelected = { ...cloneSelected(currentSelected), [category]: product };
    const matchingLook = looks.find((look) => getSelectionSignature(look.selected) === getSelectionSignature(nextSelected));
    setCurrentSelected(nextSelected);
    if (matchingLook) {
      setCurrentLookId(matchingLook.look_id);
      setCurrentReasoning(matchingLook.reasoning);
      setBaseLookReasoning(matchingLook.reasoning);
      return;
    }
    setCurrentLookId("custom");
    setCurrentReasoning(`Updated ${category} to ${product.brand} ${product.name}. ${baseLookReasoning}`);
  }

  async function handleRegenerate() {
    if (!currentSelected) {
      return;
    }
    await runEditorial("/regenerate", currentSelected, currentReasoning || baseLookReasoning);
  }

  const selectedProducts = currentSelected
    ? (Object.entries(currentSelected) as Array<[Category, Product]>)
    : [];
  const currentSelectionSignature = getSelectionSignature(currentSelected);
  const hasPendingSelectionChanges = Boolean(
    currentSelected && renderedSelectionSignature && currentSelectionSignature !== renderedSelectionSignature
  );
  const canGenerateEditorial = Boolean(currentSelected) && (!renderedSelectionSignature || hasPendingSelectionChanges);
  const hasResults = looks.length === 3 && Object.keys(productsByCategory).length > 0;
  const stageAvailability: Record<WorkspaceStage, boolean> = {
    brief: true,
    thinking: isStyling || thinkingSteps.length > 0 || Boolean(searchPlan),
    results: hasResults,
    editorial: Boolean(currentSelected)
  };

  /* ── Stage renderers ── */

  function renderBriefStage() {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className={kicker}>Step 1</p>
            <h2 className={`${heading} text-[clamp(1.85rem,3vw,2.35rem)]`}>Build the style brief</h2>
            <p className={muted}>
              Start with your photo, the occasion, the pieces you want, and any brand or styling preferences.
            </p>
          </div>
          {hasResults ? (
            <button className={secondaryBtn} type="button" onClick={() => setActiveStage("results")}>
              Reopen existing results
            </button>
          ) : null}
        </div>

        <div className="grid gap-4 min-[900px]:grid-cols-[0.78fr_1.22fr]">
          {/* Photo column */}
          <div className={innerGlass}>
            <input
              ref={fileInputRef}
              type="file"
              accept="image/*"
              onChange={onPhotoChange}
              className="hidden"
            />

            {photoPreview ? (
              <div className="relative group">
                <div className="overflow-hidden rounded-2xl border border-black/10 bg-white/60">
                  <img
                    src={photoPreview}
                    alt="Uploaded preview"
                    className="w-full max-h-[500px] object-contain"
                  />
                </div>
                <button
                  type="button"
                  onClick={() => fileInputRef.current?.click()}
                  className="absolute bottom-3 right-3 flex items-center gap-2 rounded-full bg-white/90 border border-black/10 px-3.5 py-2 text-xs font-semibold text-ink shadow-card backdrop-blur-sm transition-all hover:bg-white hover:shadow-panel"
                >
                  <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M4 16l4.586-4.586a2 2 0 012.828 0L16 16m-2-2l1.586-1.586a2 2 0 012.828 0L20 14m-6-6h.01M6 20h12a2 2 0 002-2V6a2 2 0 00-2-2H6a2 2 0 00-2 2v12a2 2 0 002 2z" />
                  </svg>
                  Change photo
                </button>
              </div>
            ) : (
              <button
                type="button"
                onClick={() => fileInputRef.current?.click()}
                className="flex flex-col items-center justify-center gap-3 w-full min-h-[280px] rounded-2xl border-2 border-dashed border-black/10 bg-white/60 text-muted transition-all hover:border-accent/30 hover:bg-accent/5 cursor-pointer"
              >
                <div className="w-14 h-14 rounded-full bg-accent/10 flex items-center justify-center">
                  <svg className="w-6 h-6 text-accent" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                    <path strokeLinecap="round" strokeLinejoin="round" d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4M17 8l-5-5-5 5M12 3v12" />
                  </svg>
                </div>
                <span className="text-sm font-medium">Upload your photo</span>
                <span className="text-xs text-muted/70">Click to browse</span>
              </button>
            )}
          </div>

          {/* Form column */}
          <div className={innerGlass}>
            <label className="flex flex-col gap-2.5 mb-4">
              <span className="text-[0.95rem] font-semibold text-ink">Occasion</span>
              <input
                className={inputStyle}
                value={occasion}
                onChange={(event) => setOccasion(event.target.value)}
                placeholder="Example: smart-casual office dinner in Mumbai"
              />
            </label>

            <div className="flex flex-col gap-2.5 mb-4">
              <span className="text-[0.95rem] font-semibold text-ink">Categories</span>
              <div className="flex flex-wrap gap-3">
                {CATEGORY_OPTIONS.map((category) => (
                  <button
                    key={category}
                    type="button"
                    className={`${chipBase} ${selectedCategories.includes(category) ? chipActive : ""}`}
                    onClick={() => toggleCategory(category)}
                  >
                    {category}
                  </button>
                ))}
              </div>
              <small className={muted}>Choose between 2 and 5 pieces for this look.</small>
            </div>

            <label className="flex flex-col gap-2.5 mb-4">
              <span className="text-[0.95rem] font-semibold text-ink">Preferred brands</span>
              <input
                className={inputStyle}
                value={preferredBrandsText}
                onChange={(event) => setPreferredBrandsText(event.target.value)}
                placeholder="Comma-separated, for example Snitch"
              />
            </label>

            <label className="flex flex-col gap-2.5 mb-4">
              <span className="text-[0.95rem] font-semibold text-ink">Style guidance</span>
              <textarea
                className={inputStyle}
                rows={4}
                value={styleGuidance}
                onChange={(event) => setStyleGuidance(event.target.value)}
                placeholder="Describe the silhouette, palette, and styling energy you want."
              />
            </label>

            <div className="flex flex-wrap gap-3">
              <button className={primaryBtn} type="button" onClick={handleStyleSubmit} disabled={isStyling}>
                {isStyling ? "Finding looks..." : "Find my looks"}
              </button>
            </div>
          </div>
        </div>
      </div>
    );
  }

  function renderThinkingStage() {
    return (
      <div className="flex flex-col gap-4">
        <div>
          <p className={kicker}>Step 2</p>
          <h2 className={`${heading} text-[clamp(1.85rem,3vw,2.35rem)]`}>Putting your looks together</h2>
          <p className={muted}>
            Hang tight while we choose pieces that fit your brief and shape three complete looks.
          </p>
        </div>

        <div className={innerGlass}>
          <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
            <h3 className={`${heading} text-xl`}>What&apos;s happening now</h3>
            <span className="text-xs font-semibold text-muted rounded-full bg-black/5 px-3 py-1">
              {isStyling ? "Working..." : "Ready"}
            </span>
          </div>
          <div className="flex flex-col gap-3">
            {thinkingSteps.length === 0 ? (
              <div className="rounded-2xl border border-dashed border-white/75 bg-white/70 p-8 text-center text-sm text-muted">
                Updates will appear here while your looks are being prepared.
              </div>
            ) : (
              thinkingSteps.map((step, index) => (
                <div
                  key={step.id}
                  className={`flex items-center gap-3 rounded-2xl border border-white/75 backdrop-blur-[10px] px-4 py-3 animate-card-in ${
                    index === thinkingSteps.length - 1
                      ? "bg-accent/5 border-accent/20"
                      : "bg-white/70"
                  }`}
                >
                  <span
                    className={`flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-xs font-semibold text-white ${
                      index === thinkingSteps.length - 1 ? "bg-accent" : "bg-ink"
                    }`}
                  >
                    {index + 1}
                  </span>
                  <span className="text-sm">{step.label}</span>
                </div>
              ))
            )}
          </div>
        </div>

        {searchPlan ? (
          <div className={innerGlass}>
            <div className="flex flex-wrap items-center justify-between gap-3 mb-2">
              <h3 className={`${heading} text-xl`}>Your request</h3>
              <span className="text-xs font-semibold text-muted rounded-full bg-black/5 px-3 py-1">
                {searchPlan.categories.length} pieces
              </span>
            </div>
            <p className={muted}>
              {occasion.trim() || "Your occasion"} with {selectedCategories.join(", ")}
              {preferredBrandsText.trim() ? ` and a focus on ${preferredBrandsText.trim()}.` : "."}
            </p>
            <div className="flex flex-wrap gap-3 mt-3">
              {selectedCategories.map((category) => (
                <span key={category} className={pill}>{category}</span>
              ))}
              {preferredBrandsText.trim() ? <span className={pill}>{preferredBrandsText.trim()}</span> : null}
            </div>
          </div>
        ) : null}

        {!isStyling && hasResults ? (
          <div className="flex flex-wrap gap-3">
            <button className={primaryBtn} type="button" onClick={() => setActiveStage("results")}>
              See my looks
            </button>
          </div>
        ) : null}
      </div>
    );
  }

  function renderResultsStage() {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className={kicker}>Step 3</p>
            <h2 className={`${heading} text-[clamp(1.85rem,3vw,2.35rem)]`}>Choose your starting look</h2>
            <p className={muted}>
              Browse the pieces, then pick the look you want to refine.
            </p>
          </div>
          <button className={secondaryBtn} type="button" onClick={() => setActiveStage("brief")}>
            Edit brief
          </button>
        </div>

        {/* Products by category */}
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className={`${heading} text-xl`}>Pieces to explore</h3>
            <span className="text-xs font-semibold text-muted rounded-full bg-black/5 px-3 py-1">
              {Object.keys(productsByCategory).length} groups
            </span>
          </div>
          {Object.keys(productsByCategory).length === 0 ? (
            <div className="rounded-2xl border border-dashed border-white/75 bg-white/70 p-8 text-center text-sm text-muted">
              Your recommended pieces will appear here once the looks are ready.
            </div>
          ) : (
            Object.entries(productsByCategory).map(([category, products], catIdx) => (
              <div key={category} className={`flex flex-col gap-4 ${catIdx > 0 ? "pt-4 border-t border-black/[0.08]" : ""}`}>
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h4 className={`${heading} text-lg`}>{category}</h4>
                  <span className="text-xs font-semibold text-muted rounded-full bg-black/5 px-3 py-1">
                    {products.length} options
                  </span>
                </div>
                <div className="grid gap-4 min-[900px]:grid-cols-2 min-[1100px]:grid-cols-3">
                  {products.map((product) => (
                    <article
                      key={product.product_url}
                      className="overflow-hidden rounded-2xl border border-white/85 bg-white/80 shadow-card animate-card-in transition-transform hover:-translate-y-0.5"
                    >
                      <div className="product-img-wrap relative overflow-hidden">
                        <img
                          src={product.image_url}
                          alt={product.name}
                          className="aspect-[4/5] w-full object-cover bg-gradient-to-b from-amber-50/70 to-orange-50/70 transition-transform duration-500 group-hover:scale-105"
                        />
                      </div>
                      <div className="flex flex-col gap-3 p-4">
                        <p className={kicker}>{product.brand}</p>
                        <h5 className={`${heading} text-2xl leading-tight`}>{product.name}</h5>
                        <p className="line-clamp-4 m-0 text-[0.92rem] leading-relaxed text-muted">{product.description}</p>
                        <div className="flex items-center justify-between gap-3 mt-auto text-[0.92rem] font-semibold text-ink">
                          <span>{currency.format(product.price)}</span>
                          <a
                            href={product.product_url}
                            target="_blank"
                            rel="noreferrer"
                            className="rounded-full border border-black/10 px-3 py-1.5 text-[0.7rem] font-bold uppercase tracking-widest text-accent no-underline transition-colors hover:border-accent/30 hover:bg-accent/5"
                          >
                            Source
                          </a>
                        </div>
                      </div>
                    </article>
                  ))}
                </div>
              </div>
            ))
          )}
        </div>

        {/* Looks */}
        <div className="flex flex-col gap-4 pt-4 border-t border-black/[0.08]">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className={`${heading} text-xl`}>Three ways to wear it</h3>
            <span className="text-xs font-semibold text-muted rounded-full bg-black/5 px-3 py-1">
              Choose one to open
            </span>
          </div>
          <div className="grid gap-4 min-[900px]:grid-cols-3">
            {looks.map((look) => (
              <article
                key={look.look_id}
                className={`flex h-full flex-col gap-4 rounded-2xl border p-5 shadow-glass backdrop-blur-[10px] animate-card-in ${
                  currentLookId === look.look_id
                    ? "border-accent/30 bg-gradient-to-b from-white/95 to-orange-50/90 shadow-[0_20px_48px_rgba(184,100,54,0.16)]"
                    : "border-white/75 bg-white/70"
                }`}
              >
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h4 className={`${heading} text-xl`}>{formatLookName(look.look_id)}</h4>
                  <span className="flex items-center justify-center w-11 h-11 rounded-full bg-gradient-to-br from-accent to-accent-deep text-white text-sm font-bold shadow-[0_6px_16px_rgba(184,100,54,0.25)]">
                    {look.score.toFixed(1)}
                  </span>
                </div>
                <p className={muted}>{look.reasoning}</p>
                <div className="flex flex-wrap gap-2">
                  {Object.entries(look.selected).map(([category, product]) => (
                    <span key={`${look.look_id}-${category}`} className={pill}>
                      {category}: {product.brand}
                    </span>
                  ))}
                </div>
                <button className={`${primaryBtn} mt-auto`} type="button" onClick={() => void handleLookSelect(look)}>
                  Try this look
                </button>
              </article>
            ))}
          </div>
        </div>
      </div>
    );
  }

  function renderEditorialStage() {
    return (
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className={kicker}>Step 4</p>
            <h2 className={`${heading} text-[clamp(1.85rem,3vw,2.35rem)]`}>Refine your look</h2>
            <p className={muted}>
              Swap pieces below, then refresh to see the updated preview.
            </p>
          </div>
          <button className={secondaryBtn} type="button" onClick={() => setActiveStage("results")}>
            Back to presets
          </button>
        </div>

        {/* Selected items */}
        {currentSelected ? (
          <div className="grid gap-3 min-[900px]:grid-cols-3 min-[1100px]:grid-cols-3">
            {selectedProducts.map(([category, product]) => (
              <article
                key={`${category}-${product.product_url}`}
                className="flex items-center gap-3 rounded-2xl border border-white/75 bg-white/70 p-3 shadow-glass backdrop-blur-[10px] transition-all hover:-translate-y-0.5 hover:shadow-card"
              >
                <img
                  src={product.image_url}
                  alt={product.name}
                  className="w-16 h-16 rounded-xl object-cover"
                />
                <div className="flex flex-col min-w-0">
                  <p className={kicker}>{category}</p>
                  <strong className="text-sm text-ink truncate">{product.brand}</strong>
                  <span className="text-xs text-muted truncate">{product.name}</span>
                </div>
              </article>
            ))}
          </div>
        ) : null}

        {/* Loading indicator */}
        {isEditorialLoading ? (
          <div className="rounded-2xl border border-accent/20 bg-gradient-to-r from-accent/5 via-accent/10 to-accent/5 bg-[length:200%_100%] animate-[shimmer_2s_ease-in-out_infinite] p-5 shadow-glass">
            <p className={kicker}>Updating preview</p>
            <h3 className={`${heading} text-xl`}>
              {editorialBlocks.length ? "Refreshing your look" : "Creating your first preview"}
            </h3>
            <p className={muted}>Your updated look is on the way.</p>
          </div>
        ) : null}

        {/* Editorial blocks */}
        {editorialBlocks.length === 0 ? (
          <div className="rounded-2xl border border-dashed border-white/75 bg-white/70 p-8 text-center text-sm text-muted">
            {isEditorialLoading
              ? "Your preview is on the way."
              : "Choose a look to see the first preview here."}
          </div>
        ) : (
          <div className="flex flex-col gap-4">
            {editorialBlocks.map((block, index) =>
              block.type === "text" ? (
                <article
                  key={`${block.type}-${index}`}
                  className="rounded-2xl border border-white/75 bg-white/70 shadow-glass backdrop-blur-[10px] p-5 text-ink leading-8 first-line:font-medium"
                >
                  {block.content}
                </article>
              ) : (
                <article
                  key={`${block.type}-${index}`}
                  className="rounded-2xl border border-white/75 bg-gradient-to-b from-white/95 to-orange-50/90 shadow-glass backdrop-blur-[10px] p-3 animate-card-in overflow-hidden"
                >
                  <img
                    src={`data:${block.mime_type ?? "image/png"};base64,${block.content}`}
                    alt="Generated editorial look"
                    className="w-full max-h-[min(72vh,900px)] object-contain rounded-xl bg-amber-50/60 max-md:max-h-[60vh]"
                  />
                </article>
              )
            )}
          </div>
        )}

        {/* Swap carousels */}
        {currentSelected ? (
          <div className="flex flex-col gap-4">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <h3 className={`${heading} text-xl`}>Try other pieces</h3>
              <span className="text-xs font-semibold text-muted rounded-full bg-black/5 px-3 py-1">
                Swap one piece at a time
              </span>
            </div>
            {selectedProducts.map(([category, selectedProduct]) => (
              <section key={`swap-${category}`} className="flex flex-col gap-3">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <h4 className={`${heading} text-lg`}>{category}</h4>
                  <span className="text-xs font-semibold text-muted rounded-full bg-black/5 px-3 py-1">
                    {(productsByCategory[category] ?? []).length} options
                  </span>
                </div>
                <div className="swap-scroll flex overflow-x-auto gap-3 pb-3 snap-x snap-mandatory">
                  {(productsByCategory[category] ?? []).map((candidate) => {
                    const isSelected = candidate.product_url === selectedProduct.product_url;
                    return (
                      <button
                        key={candidate.product_url}
                        type="button"
                        className={`min-w-[210px] max-w-[220px] flex shrink-0 flex-col overflow-hidden rounded-2xl border text-left snap-start shadow-glass backdrop-blur-[10px] transition-all hover:-translate-y-0.5 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:translate-y-0 ${
                          isSelected
                            ? "border-accent/40 bg-gradient-to-b from-white/95 to-orange-50/90 shadow-[0_18px_36px_rgba(184,100,54,0.14)]"
                            : "border-white/75 bg-white/70"
                        }`}
                        onClick={() => handleSwapSelection(category, candidate)}
                        disabled={isEditorialLoading}
                      >
                        <div className="overflow-hidden">
                          <img
                            src={candidate.image_url}
                            alt={candidate.name}
                            className="aspect-[4/5] w-full object-cover bg-gradient-to-b from-amber-50/70 to-orange-50/70 transition-transform duration-400 hover:scale-105"
                          />
                        </div>
                        <div className="flex flex-col gap-2 p-3">
                          <p className={kicker}>{candidate.brand}</p>
                          <strong className="text-sm text-ink">{candidate.name}</strong>
                          <span className="text-xs text-muted">{currency.format(candidate.price)}</span>
                        </div>
                        <span
                          className={`mt-auto mx-3 mb-3 w-fit rounded-full px-2.5 py-1 text-[0.68rem] font-bold uppercase tracking-widest ${
                            isSelected
                              ? "bg-accent/10 text-accent-deep"
                              : "bg-black/5 text-muted"
                          }`}
                        >
                          {isSelected ? "Selected" : "Try this"}
                        </span>
                      </button>
                    );
                  })}
                </div>
              </section>
            ))}
          </div>
        ) : null}

        {/* Sticky action bar */}
        {currentSelected ? (
          <div className="sticky bottom-3 z-10 flex flex-col gap-4 rounded-3xl border border-white/80 bg-white/90 p-4 shadow-[0_18px_45px_rgba(70,48,25,0.16)] backdrop-blur-[18px] min-[900px]:flex-row min-[900px]:items-center min-[900px]:justify-between max-md:bottom-2 max-md:pb-[calc(1rem+env(safe-area-inset-bottom,0px))]">
            <div>
              <p className={kicker}>Ready when you are</p>
              <strong className="text-sm text-ink">
                {hasPendingSelectionChanges ? "Your new mix is ready to preview" : "Your preview is up to date"}
              </strong>
            </div>
            <button
              className={primaryBtn}
              type="button"
              onClick={() => void handleRegenerate()}
              disabled={isEditorialLoading || !canGenerateEditorial}
            >
              {isEditorialLoading
                ? "Updating..."
                : renderedSelectionSignature
                  ? "Refresh preview"
                  : "Create preview"}
            </button>
          </div>
        ) : null}
      </div>
    );
  }

  function renderStageContent() {
    switch (activeStage) {
      case "brief":
        return renderBriefStage();
      case "thinking":
        return renderThinkingStage();
      case "results":
        return renderResultsStage();
      case "editorial":
        return renderEditorialStage();
      default:
        return null;
    }
  }

  return (
    <div className="mx-auto max-w-[1520px] px-2 py-4 pb-10">
      {/* Hero */}
      <header className="hero-glow relative grid gap-5 overflow-hidden rounded-4xl border border-white/70 bg-gradient-to-br from-white/95 to-amber-50/85 p-[clamp(2rem,4vw,3.5rem)] shadow-panel backdrop-blur-[18px] animate-panel-in min-[900px]:grid-cols-[1.25fr_0.75fr]">
        <div>
          <p className={kicker}>Personal styling workspace</p>
          <h1 className={`${heading} max-w-[12ch] text-[clamp(2.9rem,5vw,5rem)] leading-[0.92] max-md:max-w-none`}>
            AI Occasion Stylist
          </h1>
          <p className={muted}>
            Upload your photo, tell us the occasion, choose the pieces you want, and compare complete looks before refining one.
          </p>
        </div>
        <div className="flex flex-wrap gap-3 content-start">
          <span className={pill}>Photo-first styling</span>
          <span className={pill}>Three complete looks</span>
          <span className={pill}>Swap pieces in place</span>
        </div>
      </header>

      {/* Error */}
      {error ? (
        <section className="mt-4 rounded-2xl border border-red-500/20 bg-red-950 p-4 text-red-50 shadow-[0_16px_40px_rgba(69,10,10,0.24)]">
          {error}
        </section>
      ) : null}

      {/* Main layout */}
      <main className="mt-5 grid gap-5 min-[1100px]:grid-cols-[320px_1fr]">
        {/* Sidebar — just the stepper */}
        <aside className={`${glass} p-5 animate-panel-in min-[1100px]:sticky min-[1100px]:top-5 self-start`}>
          <div className="mb-4">
            <p className={kicker}>Your journey</p>
            <h2 className={`${heading} text-[clamp(1.85rem,3vw,2.35rem)]`}>Step by step</h2>
          </div>

          <div className="grid">
            {WORKSPACE_STAGES.map((stage, index) => {
              const accessible = stageAvailability[stage.id];
              const current = activeStage === stage.id;
              const complete =
                (stage.id === "brief" && (isStyling || hasResults || Boolean(currentSelected))) ||
                (stage.id === "thinking" && hasResults) ||
                (stage.id === "results" && Boolean(currentSelected)) ||
                (stage.id === "editorial" && editorialBlocks.length > 0 && activeStage === "editorial");

              return (
                <button
                  key={stage.id}
                  type="button"
                  className={`stepper-connector ${current || complete ? "stepper-done" : ""} relative flex items-start gap-3 w-full mb-2 p-4 rounded-2xl border text-left backdrop-blur-[10px] transition-all hover:-translate-y-0.5 disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:translate-y-0 ${
                    current
                      ? "border-accent/30 bg-gradient-to-b from-white/95 to-orange-50/90 shadow-[0_16px_32px_rgba(184,100,54,0.12)]"
                      : complete
                        ? "border-emerald-400/20 bg-white/70 shadow-glass"
                        : "border-white/80 bg-white/70 shadow-glass"
                  }`}
                  disabled={!accessible}
                  onClick={() => {
                    if (accessible) {
                      setActiveStage(stage.id);
                    }
                  }}
                >
                  <span
                    className={`flex h-9 w-9 shrink-0 items-center justify-center rounded-full text-sm font-semibold ${
                      current || complete ? "bg-ink text-white" : "bg-black/[0.08] text-ink"
                    }`}
                  >
                    {complete ? (
                      <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
                        <polyline points="20 6 9 17 4 12" />
                      </svg>
                    ) : (
                      index + 1
                    )}
                  </span>
                  <span className="flex flex-col gap-1">
                    <strong className="text-[0.92rem] font-bold text-ink">{stage.label}</strong>
                    <small className="text-xs leading-relaxed text-muted">{stage.description}</small>
                  </span>
                </button>
              );
            })}
          </div>
        </aside>

        {/* Stage content */}
        <section className={`${glass} p-5 min-h-[calc(100vh-13rem)] max-md:min-h-0 max-md:rounded-2xl`}>
          {renderStageContent()}
        </section>
      </main>
    </div>
  );
}
