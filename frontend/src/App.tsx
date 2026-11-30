import { useState } from "react";
import { UseCaseSidebar } from "./components/UseCaseSidebar";
import type { UseCaseId } from "./config/useCases";
import ScreenGenerator from "./pages/ScreenGenerator";
import WireframeGenerator from "./pages/WireframeGenerator";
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
    </>
  );
}

export default App;