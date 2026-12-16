"use client";

import {
  useState,
  useRef,
  useEffect,
  useCallback,
  useId,
} from "react";

import type { CitationDocument } from "./types";

import { getCitationLabel } from "./citation-parser";

import { CitationPopover } from "./citation-popover";


// ============================================================
// 1. 组件参数
// ============================================================

interface CitationChipProps {
  documents: CitationDocument[];

  apiBaseUrl: string;
}


// ============================================================
// 2. 卡片位置
// ============================================================

interface PopoverPosition {
  left: number;

  width: number;

  maxHeight: number;

  above: boolean;
}


// ============================================================
// 3. Citation Chip
// ============================================================

export function CitationChip({
  documents,
  apiBaseUrl,
}: CitationChipProps) {

  const [open, setOpen] = useState(false);

  const [position, setPosition] =
    useState<PopoverPosition>({
      left: 0,
      width: 352,
      maxHeight: 360,
      above: false,
    });

  const rootRef = useRef<HTMLSpanElement>(null);

  const buttonRef = useRef<HTMLButtonElement>(null);

  // 点击后固定打开
  const pinnedRef = useRef(false);

  // 鼠标移出后的关闭计时器
  const closeTimer = useRef<
    ReturnType<typeof setTimeout> | null
  >(null);

  const popoverId = useId();


  // ----------------------------------------------------------
  // 4. 清除关闭计时器
  // ----------------------------------------------------------

  const clearCloseTimer = useCallback(() => {

    if (closeTimer.current !== null) {

      clearTimeout(closeTimer.current);

      closeTimer.current = null;
    }

  }, []);


  // ----------------------------------------------------------
  // 5. 计算卡片展开位置
  // ----------------------------------------------------------

  const updatePosition = useCallback(() => {

    if (!rootRef.current) {
      return;
    }

    const rect =
      rootRef.current.getBoundingClientRect();

    const viewportWidth = window.innerWidth;

    const viewportHeight = window.innerHeight;

    const margin = 12;

    const width = Math.min(
      352,
      Math.max(0, viewportWidth - margin * 2)
    );

    // 尽量避免卡片超出浏览器左右边界
    const viewportLeft = Math.max(
      margin,
      Math.min(
        rect.left,
        viewportWidth - width - margin
      )
    );

    const spaceBelow =
      viewportHeight - rect.bottom;

    const spaceAbove = rect.top;

    // 下方空间不足时，尝试向上展开
    const above =
      spaceBelow < 240 &&
      spaceAbove > spaceBelow;

    const availableHeight = above
      ? spaceAbove
      : spaceBelow;

    setPosition({
      left: viewportLeft - rect.left,
      width,
      above,
      maxHeight: Math.max(
        40,
        Math.min(360, availableHeight - 16)
      ),
    });

  }, []);


  // ----------------------------------------------------------
  // 6. 打开与关闭卡片
  // ----------------------------------------------------------

  const showPopover = useCallback(() => {

    clearCloseTimer();

    updatePosition();

    setOpen(true);

  }, [clearCloseTimer, updatePosition]);


  const closePopover = useCallback(() => {

    clearCloseTimer();

    pinnedRef.current = false;

    setOpen(false);

  }, [clearCloseTimer]);


  // ----------------------------------------------------------
  // 7. 鼠标悬停
  // ----------------------------------------------------------

  function handleMouseEnter() {

    showPopover();
  }


  function handleMouseLeave() {

    clearCloseTimer();

    if (pinnedRef.current) {
      return;
    }

    closeTimer.current = setTimeout(() => {

      if (!pinnedRef.current) {

        const focusedInside =
          rootRef.current?.contains(
            window.document.activeElement
          );

        if (!focusedInside) {
          setOpen(false);
        }
      }

    }, 180);
  }


  // ----------------------------------------------------------
  // 8. 点击小批注
  // ----------------------------------------------------------

  function handleClick() {

    if (pinnedRef.current) {

      closePopover();

    } else {

      pinnedRef.current = true;

      showPopover();
    }
  }


  // ----------------------------------------------------------
  // 9. 外部点击、Esc、窗口变化
  // ----------------------------------------------------------

  useEffect(() => {

    if (!open) {
      return;
    }

    function handleOutsideClick(
      event: PointerEvent
    ) {

      const target = event.target;

      if (
        target instanceof Node &&
        !rootRef.current?.contains(target)
      ) {
        closePopover();
      }
    }

    function handleKeyDown(
      event: KeyboardEvent
    ) {

      if (event.key === "Escape") {

        closePopover();

        buttonRef.current?.focus();
      }
    }

    window.document.addEventListener(
      "pointerdown",
      handleOutsideClick
    );

    window.document.addEventListener(
      "keydown",
      handleKeyDown
    );

    window.addEventListener(
      "resize",
      updatePosition
    );

    window.addEventListener(
      "scroll",
      updatePosition,
      true
    );

    return () => {

      window.document.removeEventListener(
        "pointerdown",
        handleOutsideClick
      );

      window.document.removeEventListener(
        "keydown",
        handleKeyDown
      );

      window.removeEventListener(
        "resize",
        updatePosition
      );

      window.removeEventListener(
        "scroll",
        updatePosition,
        true
      );
    };

  }, [open, closePopover, updatePosition]);


  // 组件卸载时清除计时器
  useEffect(() => {

    return clearCloseTimer;

  }, [clearCloseTimer]);


  // ----------------------------------------------------------
  // 10. 渲染小批注
  // ----------------------------------------------------------

  if (documents.length === 0) {
    return null;
  }

  const label = getCitationLabel(documents);

  return (
    <span
      ref={rootRef}
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      onBlur={(event) => {

        if (
          !event.currentTarget.contains(
            event.relatedTarget
          )
        ) {
          closePopover();
        }
      }}
      className="
        relative ml-1 inline-block
        align-baseline normal-case
      "
    >

      {/* 灰色句末引用标签 */}
      <button
        ref={buttonRef}
        type="button"
        aria-expanded={open}
        aria-controls={open ? popoverId : undefined}
        aria-label={`查看 ${documents.length} 份参考文档`}
        onClick={handleClick}
        className="
          inline-flex cursor-pointer
          items-center rounded-full
          border-0 px-2 py-0.5
          text-[10px] font-medium
          leading-4 whitespace-nowrap
          bg-zinc-100 text-zinc-600
          hover:bg-zinc-200
          focus-visible:outline-2
          focus-visible:outline-offset-2
          focus-visible:outline-blue-500
          dark:bg-zinc-800
          dark:text-zinc-300
          dark:hover:bg-zinc-700
        "
      >
        {label}
      </button>

      {/* 展开的引用卡片 */}
      {open && (
        <span
          className="
            absolute z-50 block
            cursor-default text-left
            font-normal
          "
          style={{
            left: position.left,

            width: position.width,

            top: position.above
              ? undefined
              : "100%",

            bottom: position.above
              ? "100%"
              : undefined,

            paddingTop: position.above ? 0 : 6,

            paddingBottom: position.above ? 6 : 0,
          }}
        >

          <span
            className="
              block overflow-y-auto
              rounded-xl shadow-lg
            "
            style={{
              maxHeight: position.maxHeight,
            }}
          >

            <CitationPopover
              id={popoverId}
              documents={documents}
              apiBaseUrl={apiBaseUrl}
            />

          </span>

        </span>
      )}

    </span>
  );
}