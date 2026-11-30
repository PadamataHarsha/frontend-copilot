import { useCases, type UseCaseId } from "../config/useCases";

interface UseCaseSidebarProps {
  selectedUseCase: UseCaseId;
  onSelectUseCase: (id: UseCaseId) => void;
}

export function UseCaseSidebar({
  selectedUseCase,
  onSelectUseCase,
}: UseCaseSidebarProps) {
  return (
    <aside className="sidebar" aria-label="Primary navigation">
      <div className="sidebar-label">USE CASES</div>
      <nav className="use-case-nav" aria-label="Use cases">
        <ul className="use-case-list">
          {useCases.map((useCase) => (
            <li key={useCase.id}>
              <button
                className={`sidebar-link${selectedUseCase === useCase.id ? " sidebar-link-active" : ""}`}
                type="button"
                aria-current={selectedUseCase === useCase.id ? "page" : undefined}
                onClick={() => onSelectUseCase(useCase.id)}
              >
                <span className="sidebar-link-icon" aria-hidden="true">
                  {useCase.badge}
                </span>
                <span>{useCase.title}</span>
              </button>
            </li>
          ))}
        </ul>
      </nav>
      <div className="sidebar-footer">
        <span>Workspace</span>
        <span className="workspace-status"><span aria-hidden="true" /> Ready</span>
      </div>
    </aside>
  );
}