/**
 * What can be done with an entity from a page: a single menu on each row, or two buttons in
 * a profile header.
 */
import React from "react";
import { MoreHorizontal } from "lucide-react";
import type { AskChip } from "../../lib/askSession";
import { askAboutEntity } from "../ask/askAbout";
import { ToolbarPopover } from "./ToolbarPopover";

interface EntityActionProps {
  entity: AskChip;
  onShowInGraph?: (id: string, name?: string) => void;
}

export const RowActions: React.FC<
  EntityActionProps & { first?: { label: string; run: () => void; testId?: string } }
> = ({ entity, onShowInGraph, first }) => (
  <span className="row-actions">
    <ToolbarPopover
      align="end"
      panelLabel={`Actions for ${entity.name}`}
      button={<MoreHorizontal className="w-4 h-4" aria-hidden="true" />}
      buttonProps={{
        className: "btn btn-ghost btn-icon row-actions-btn",
        "aria-label": `Actions for ${entity.name}`,
        title: "Row actions",
        "data-testid": `row-actions-${entity.id}`,
      }}
    >
      {(close) => {
        // Close first, so focus is back on the row before an action moves it elsewhere.
        const item = (label: string, run: () => void, testId?: string) => (
          <button
            type="button"
            className="toolbar-menu-item"
            data-testid={testId}
            onClick={() => {
              close();
              run();
            }}
          >
            {label}
          </button>
        );
        return (
          <div className="row-actions-menu">
            {first && item(first.label, first.run, first.testId)}
            {item("Ask about this", () => askAboutEntity(entity), `ask-about-${entity.id}`)}
            {onShowInGraph && item("Show on canvas", () => onShowInGraph(entity.id, entity.name), `show-in-graph-${entity.id}`)}
          </div>
        );
      }}
    </ToolbarPopover>
  </span>
);

export const EntityButtons: React.FC<EntityActionProps> = ({ entity, onShowInGraph }) => (
  <span className="entity-buttons">
    <button type="button" className="btn btn-secondary" onClick={() => askAboutEntity(entity)} data-testid="ask-about-btn">
      Ask about this
    </button>
    {onShowInGraph && (
      <button type="button" className="btn btn-secondary" onClick={() => onShowInGraph(entity.id, entity.name)} data-testid="show-in-graph-btn">
        Show on canvas
      </button>
    )}
  </span>
);
