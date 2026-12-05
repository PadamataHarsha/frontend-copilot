import { useState } from "react";
import { UseCaseSidebar } from "./components/UseCaseSidebar";
import type { UseCaseId } from "./config/useCases";
import FormGenerator from "./pages/FormGenerator";
import ScreenGenerator from "./pages/ScreenGenerator";
import WireframeGenerator from "./pages/WireframeGenerator";
import AccessibilityReviewer from "./pages/AccessibilityReviewer";
import UITestGenerator from "./pages/UITestGenerator";
import "./App.css";

function App() {
  const [selectedUseCase, setSelectedUseCase] = useState<UseCaseId>("uc01");

  return (
    <>
      <div hidden={selectedUseCase !== "uc01"}>
        <WireframeGenerator
          selectedUseCase={selectedUseCase}
          onSelectUseCase={setSelectedUseCase}
        />
      </div>
      <div className="app-shell" hidden={selectedUseCase !== "uc02"}>
      <ScreenGenerator
        sidebar={
          <UseCaseSidebar
            selectedUseCase={selectedUseCase}
            onSelectUseCase={setSelectedUseCase}
          />
        }
      />
      </div>
      <div className="app-shell" hidden={selectedUseCase !== "uc03"}>
        <FormGenerator
          sidebar={
            <UseCaseSidebar
              selectedUseCase={selectedUseCase}
              onSelectUseCase={setSelectedUseCase}
            />
          }
        />
      </div>
      <div className="app-shell" hidden={selectedUseCase !== "uc06"}>
        <AccessibilityReviewer
          sidebar={
            <UseCaseSidebar
              selectedUseCase={selectedUseCase}
              onSelectUseCase={setSelectedUseCase}
            />
          }
        />
      </div>
      <div className="app-shell" hidden={selectedUseCase !== "uc13"}>
        <UITestGenerator
          sidebar={
            <UseCaseSidebar
              selectedUseCase={selectedUseCase}
              onSelectUseCase={setSelectedUseCase}
            />
          }
        />
      </div>
    </>
  );
}

export default App;