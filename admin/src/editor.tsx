import Image from "@tiptap/extension-image";
import Link from "@tiptap/extension-link";
import Placeholder from "@tiptap/extension-placeholder";
import { EditorContent, useEditor } from "@tiptap/react";
import StarterKit from "@tiptap/starter-kit";
import { useEffect } from "react";

export function RichEditor({ value, onChange, placeholder = "Полный текст разбора" }: { value: string; onChange: (html: string) => void; placeholder?: string }) {
  const editor = useEditor({
    extensions: [
      StarterKit.configure({ heading: { levels: [2, 3] } }),
      Link.configure({ openOnClick: false }),
      Image,
      Placeholder.configure({ placeholder }),
    ],
    content: value,
    onUpdate: ({ editor: current }) => onChange(current.getHTML()),
  });
  useEffect(() => {
    if (!editor || editor.isFocused) return;
    if (editor.getHTML() !== value) editor.commands.setContent(value || "", false);
  }, [editor, value]);
  if (!editor) return null;
  return (
    <div className="editor">
      <div className="toolbar">
        <button type="button" onClick={() => editor.chain().focus().toggleBold().run()}>Жирный</button>
        <button type="button" onClick={() => editor.chain().focus().toggleItalic().run()}>Курсив</button>
        <button type="button" onClick={() => editor.chain().focus().toggleHeading({ level: 2 }).run()}>Заголовок</button>
        <button type="button" onClick={() => editor.chain().focus().toggleBulletList().run()}>Список</button>
        <button type="button" onClick={() => editor.chain().focus().toggleBlockquote().run()}>Акцент</button>
      </div>
      <EditorContent editor={editor} />
    </div>
  );
}
