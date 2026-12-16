import {
  useState,
  useRef,
  useEffect,
  useLayoutEffect,
  useCallback,
  type ChangeEvent,
} from "react";

import { toast } from "sonner";
import { ContentBlock } from "@langchain/core/messages";
import { fileToContentBlock } from "@/lib/multimodal-utils";


export const SUPPORTED_FILE_TYPES = [
  "image/jpeg",
  "image/png",
  "image/gif",
  "image/webp",
  "application/pdf",
];


interface UseFileUploadOptions {
  initialBlocks?: ContentBlock.Multimodal.Data[];

  // 返回 true：文件已由外部处理
  // 返回 false：继续原有 PDF / Image 处理
  onFiles?: (
    files: File[]
  ) => boolean | Promise<boolean>;
}


function isDuplicate(
  file: File,
  blocks: ContentBlock.Multimodal.Data[],
) {
  if (file.type === "application/pdf") {
    return blocks.some(
      (b) =>
        b.type === "file" &&
        b.mimeType === "application/pdf" &&
        b.metadata?.filename === file.name,
    );
  }

  if (SUPPORTED_FILE_TYPES.includes(file.type)) {
    return blocks.some(
      (b) =>
        b.type === "image" &&
        b.metadata?.name === file.name &&
        b.mimeType === file.type,
    );
  }

  return false;
}


export function useFileUpload({
  initialBlocks = [],
  onFiles,
}: UseFileUploadOptions = {}) {

  const [contentBlocks, setContentBlocks] =
    useState<ContentBlock.Multimodal.Data[]>(
      initialBlocks
    );

  const dropRef = useRef<HTMLDivElement>(null);

  const [dragOver, setDragOver] = useState(false);

  const dragCounter = useRef(0);

  const processingRef = useRef(false);


  // ==================================================
  // 1. 统一文件处理入口
  // ==================================================

  const handleFiles = useCallback(
    async (files: File[]) => {

      if (!files.length || processingRef.current) {
        return;
      }

      processingRef.current = true;

      try {

        // 优先交给 Workspace 文件路由
        if (onFiles && await onFiles(files)) {
          return;
        }

        // 原有 PDF / Image 处理逻辑
        const validFiles = files.filter(
          (file) =>
            SUPPORTED_FILE_TYPES.includes(file.type)
        );

        const invalidFiles = files.filter(
          (file) =>
            !SUPPORTED_FILE_TYPES.includes(file.type)
        );

        const duplicateFiles = validFiles.filter(
          (file) =>
            isDuplicate(file, contentBlocks)
        );

        const uniqueFiles = validFiles.filter(
          (file) =>
            !isDuplicate(file, contentBlocks)
        );

        if (invalidFiles.length > 0) {
          toast.error(
            "Unsupported file type. Please upload a supported file."
          );
        }

        if (duplicateFiles.length > 0) {
          toast.error(
            `Duplicate file(s): ${duplicateFiles
              .map((file) => file.name)
              .join(", ")}`
          );
        }

        if (uniqueFiles.length > 0) {

          const newBlocks = await Promise.all(
            uniqueFiles.map(fileToContentBlock)
          );

          setContentBlocks(
            (prev) => [...prev, ...newBlocks]
          );
        }

      } catch (error) {

        toast.error(
          error instanceof Error
            ? error.message
            : "File upload failed"
        );

      } finally {

        processingRef.current = false;
      }
    },

    [contentBlocks, onFiles],
  );


  // 全局监听器始终使用最新的文件处理函数
  const handleFilesRef = useRef(handleFiles);

  useLayoutEffect(() => {
    handleFilesRef.current = handleFiles;
  }, [handleFiles]);


  // ==================================================
  // 2. 点击选择文件
  // ==================================================

  const handleFileUpload = (
    event: ChangeEvent<HTMLInputElement>,
  ) => {

    const files = Array.from(
      event.currentTarget.files ?? []
    );

    event.currentTarget.value = "";

    void handleFilesRef.current(files);
  };


  // ==================================================
  // 3. 拖拽上传文件
  // ==================================================

  useEffect(() => {

    const element = dropRef.current;

    if (!element) return;

    const hasFiles = (event: DragEvent) =>
      event.dataTransfer?.types?.includes("Files");


    const handleWindowDragEnter = (
      event: DragEvent
    ) => {

      if (!hasFiles(event)) return;

      dragCounter.current += 1;

      setDragOver(true);
    };


    const handleWindowDragLeave = (
      event: DragEvent
    ) => {

      if (!hasFiles(event)) return;

      dragCounter.current -= 1;

      if (dragCounter.current <= 0) {

        dragCounter.current = 0;

        setDragOver(false);
      }
    };


    const handleWindowDrop = (
      event: DragEvent
    ) => {

      dragCounter.current = 0;

      setDragOver(false);

      if (event.defaultPrevented) return;

      const files = Array.from(
        event.dataTransfer?.files ?? []
      );

      if (!files.length) return;

      event.preventDefault();
      event.stopPropagation();

      // 不再直接检查 SUPPORTED_FILE_TYPES
      void handleFilesRef.current(files);
    };


    const handleWindowDragEnd = () => {

      dragCounter.current = 0;

      setDragOver(false);
    };


    const handleWindowDragOver = (
      event: DragEvent
    ) => {

      if (!hasFiles(event)) return;

      event.preventDefault();
    };


    const handleDragOver = (
      event: DragEvent
    ) => {

      if (!hasFiles(event)) return;

      event.preventDefault();
      event.stopPropagation();

      setDragOver(true);
    };


    const handleDragEnter = (
      event: DragEvent
    ) => {

      if (!hasFiles(event)) return;

      event.preventDefault();
      event.stopPropagation();

      setDragOver(true);
    };


    const handleDragLeave = (
      event: DragEvent
    ) => {

      if (!hasFiles(event)) return;

      event.preventDefault();
      event.stopPropagation();

      setDragOver(false);
    };


    window.addEventListener(
      "dragenter",
      handleWindowDragEnter
    );

    window.addEventListener(
      "dragleave",
      handleWindowDragLeave
    );

    window.addEventListener(
      "drop",
      handleWindowDrop
    );

    window.addEventListener(
      "dragend",
      handleWindowDragEnd
    );

    window.addEventListener(
      "dragover",
      handleWindowDragOver
    );

    element.addEventListener(
      "dragover",
      handleDragOver
    );

    element.addEventListener(
      "dragenter",
      handleDragEnter
    );

    element.addEventListener(
      "dragleave",
      handleDragLeave
    );


    return () => {

      element.removeEventListener(
        "dragover",
        handleDragOver
      );

      element.removeEventListener(
        "dragenter",
        handleDragEnter
      );

      element.removeEventListener(
        "dragleave",
        handleDragLeave
      );

      window.removeEventListener(
        "dragenter",
        handleWindowDragEnter
      );

      window.removeEventListener(
        "dragleave",
        handleWindowDragLeave
      );

      window.removeEventListener(
        "drop",
        handleWindowDrop
      );

      window.removeEventListener(
        "dragend",
        handleWindowDragEnd
      );

      window.removeEventListener(
        "dragover",
        handleWindowDragOver
      );

      dragCounter.current = 0;
    };

  }, []);


  // ==================================================
  // 4. 粘贴文件
  // ==================================================

  const handlePaste = (
    event: React.ClipboardEvent<
      HTMLTextAreaElement | HTMLInputElement
    >,
  ) => {

    const files: File[] = [];

    for (const item of Array.from(
      event.clipboardData.items
    )) {

      if (item.kind === "file") {

        const file = item.getAsFile();

        if (file) files.push(file);
      }
    }

    // 普通文字粘贴保持不变
    if (!files.length) return;

    event.preventDefault();

    void handleFilesRef.current(files);
  };


  // ==================================================
  // 5. 附件状态管理
  // ==================================================

  const removeBlock = (idx: number) => {

    setContentBlocks(
      (prev) =>
        prev.filter((_, i) => i !== idx)
    );
  };


  const resetBlocks = () => {

    setContentBlocks([]);
  };


  return {
    contentBlocks,
    setContentBlocks,
    handleFileUpload,
    dropRef,
    removeBlock,
    resetBlocks,
    dragOver,
    handlePaste,
  };
}