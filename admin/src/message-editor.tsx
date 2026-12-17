import { useEffect, useRef } from "react";

const COMMANDS = [
  ["bold", "Ж", "Жирный"],
  ["italic", "К", "Курсив"],
  ["underline", "Ч", "Подчёркнутый"],
  ["strikeThrough", "З", "Зачёркнутый"],
] as const;

function editorHtml(source: string) {
  const escaped = source.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return escaped.replace(/&lt;(\/?(?:b|strong|i|em|u|ins|s|strike|del))&gt;/gi, "<$1>").replace(/\n/g, "<br>");
}

function serialize(node: Node): string {
  if (node.nodeType === Node.TEXT_NODE) {
    return (node.textContent || "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  if (node.nodeType !== Node.ELEMENT_NODE) return "";
  const element = node as HTMLElement;
  if (element.tagName === "BR") return "\n";
  const inner = [...element.childNodes].map(serialize).join("");
  const tags: Record<string, string> = { B: "b", STRONG: "b", I: "i", EM: "i", U: "u", S: "s", STRIKE: "s", DEL: "s" };
  const tag = tags[element.tagName];
  if (tag) return `<${tag}>${inner}</${tag}>`;
  if (element.tagName === "DIV" || element.tagName === "P") return `${inner.replace(/\n$/, "")}\n`;
  return inner;
}

function messageText(node: HTMLElement) {
  return serialize(node).replace(/\n+$/g, "");
}

export function MessageEditor({
  value,
  onChange,
  name,
}: {
  value: string;
  onChange?: (value: string) => void;
  name?: string;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const hidden = useRef<HTMLInputElement>(null);

  useEffect(() => {
    const field = ref.current;
    if (!field || messageText(field) === value) return;
    field.innerHTML = editorHtml(value);
  }, [value]);

  function emit() {
    const field = ref.current;
    if (!field) return;
    const text = messageText(field);
    if (hidden.current) hidden.current.value = text;
    onChange?.(text);
  }

  function apply(command: string) {
    ref.current?.focus();
    document.execCommand(command);
    emit();
  }

  return (
    <div>
      <div className="format-bar">
        {COMMANDS.map(([command, label, title]) => (
          <button
            key={command}
            type="button"
            title={title}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => apply(command)}
          >
            {label}
          </button>
        ))}
      </div>
      <div
        ref={ref}
        className="rich-text"
        contentEditable
        role="textbox"
        aria-multiline="true"
        suppressContentEditableWarning
        onInput={emit}
      />
      {name ? <input ref={hidden} type="hidden" name={name} defaultValue={value} /> : null}
    </div>
  );
}
