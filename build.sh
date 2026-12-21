#!/usr/bin/env bash
# Connie's Uploader - Linux/macOS build script.

set -euo pipefail

RED='\033[0;31m'
GREEN='\033[0;32m'
YELLOW='\033[1;33m'
BLUE='\033[0;34m'
NC='\033[0m'

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$SCRIPT_DIR"

APP_NAME="ConniesUploader"
VERSION="3.2.0"
PYTHON_MIN_MINOR=11
PYTHON_MAX_MINOR=13
GO_VERSION_MIN="1.26.10"

PYTHON_CMD=""
VENV_DIR="$SCRIPT_DIR/venv"
PLATFORM="$(uname -s)"

case "$PLATFORM" in
    MINGW*|MSYS*|CYGWIN*)
        SIDECAR_NAME="uploader.exe"
        DIST_EXE="dist/$APP_NAME.exe"
        ADD_DATA_SEP=";"
        VENV_PYTHON="$VENV_DIR/Scripts/python.exe"
        PYI_ARCHIVE_VIEWER="$VENV_DIR/Scripts/pyi-archive_viewer.exe"
        ;;
    *)
        SIDECAR_NAME="uploader"
        DIST_EXE="dist/$APP_NAME"
        ADD_DATA_SEP=":"
        VENV_PYTHON="$VENV_DIR/bin/python"
        PYI_ARCHIVE_VIEWER="$VENV_DIR/bin/pyi-archive_viewer"
        ;;
esac

print_header() {
    echo -e "${BLUE}========================================================${NC}"
    echo -e "${BLUE}      Connie's Uploader - Build Tool${NC}"
    echo -e "${BLUE}      Version: $VERSION${NC}"
    echo -e "${BLUE}      Platform: $PLATFORM $(uname -m)${NC}"
    echo -e "${BLUE}========================================================${NC}"
    echo
}

print_step() {
    echo -e "${GREEN}[$1] $2${NC}"
}

print_error() {
    echo -e "${RED}[ERROR] $1${NC}" >&2
}

print_warning() {
    echo -e "${YELLOW}[WARNING] $1${NC}"
}

show_help() {
    echo "Usage: $0 [OPTION]"
    echo
    echo "Options:"
    echo "  (no args)    Full build"
    echo "  clean        Clean build artifacts and exit"
    echo "  --clean      Clean build artifacts before building"
    echo "  --ci         Accepted for parity with build_uploader.bat"
    echo "  help, -h     Show this help message"
}

version_ge() {
    local current="$1"
    local required="$2"
    local IFS=.
    local -a current_parts required_parts

    current="${current%%[^0-9.]*}"
    required="${required%%[^0-9.]*}"
    read -r -a current_parts <<< "$current"
    read -r -a required_parts <<< "$required"

    for i in 0 1 2; do
        local current_part="${current_parts[$i]:-0}"
        local required_part="${required_parts[$i]:-0}"
        current_part="${current_part:-0}"
        required_part="${required_part:-0}"

        if ((10#$current_part > 10#$required_part)); then
            return 0
        fi
        if ((10#$current_part < 10#$required_part)); then
            return 1
        fi
    done

    return 0
}

python_is_compatible() {
    "$1" -c "import sys; v=sys.version_info; raise SystemExit(0 if v.major == 3 and $PYTHON_MIN_MINOR <= v.minor <= $PYTHON_MAX_MINOR else 1)" >/dev/null 2>&1
}

find_python() {
    local candidates=(python3.13 python3.12 python3.11 python3 python)

    for candidate in "${candidates[@]}"; do
        if command -v "$candidate" >/dev/null 2>&1 && python_is_compatible "$candidate"; then
            PYTHON_CMD="$candidate"
            return 0
        fi
    done

    return 1
}

install_packages() {
    local debian_pkgs="$1"
    local brew_pkgs="$2"
    local dnf_pkgs="$3"
    local pacman_pkgs="$4"

    if command -v brew >/dev/null 2>&1; then
        echo "  - Using Homebrew to install packages..."
        brew install $brew_pkgs
    elif command -v apt-get >/dev/null 2>&1; then
        echo "  - Using apt-get to install packages (requires sudo)..."
        sudo apt-get update
        sudo apt-get install -y $debian_pkgs
    elif command -v dnf >/dev/null 2>&1; then
        echo "  - Using dnf to install packages (requires sudo)..."
        sudo dnf install -y $dnf_pkgs
    elif command -v pacman >/dev/null 2>&1; then
        echo "  - Using pacman to install packages (requires sudo)..."
        sudo pacman -Sy --noconfirm $pacman_pkgs
    else
        print_error "No supported package manager found (brew, apt-get, dnf, pacman)."
        return 1
    fi
}

check_python() {
    print_step "1/6" "Checking Python installation..."

    if ! find_python; then
        print_warning "Compatible Python not found. Attempting to install via package manager..."
        install_packages "python3 python3-venv python3-pip" "python@3.11" "python3" "python311" || exit 1
        
        if ! find_python; then
            print_error "Failed to install a compatible Python via package manager."
            echo "Install Python 3.11, 3.12, or 3.13 manually and rerun this script."
            exit 1
        fi
    fi

    local python_version
    python_version="$($PYTHON_CMD --version 2>&1 | awk '{print $2}')"
    echo "  - Found Python $python_version via $PYTHON_CMD"

    if ! "$PYTHON_CMD" -c "import tkinter" >/dev/null 2>&1; then
        print_warning "tkinter module not found. Attempting to install via package manager..."
        install_packages "python3-tk" "tcl-tk" "python3-tkinter" "tk" || exit 1
        
        if ! "$PYTHON_CMD" -c "import tkinter" >/dev/null 2>&1; then
            print_error "Failed to install tkinter via package manager."
            echo "Install your system's tkinter package manually and rerun this script."
            exit 1
        fi
    fi
    echo "  - Python tkinter module is available"
}

check_go() {
    print_step "2/6" "Checking Go installation..."

    local go_missing=false
    if ! command -v go >/dev/null 2>&1; then
        print_warning "Go not found. Attempting to install via package manager..."
        go_missing=true
    else
        local go_version
        go_version="$(go version | awk '{print $3}' | sed 's/^go//')"
        if ! version_ge "$go_version" "$GO_VERSION_MIN"; then
            print_warning "Go $go_version found, but Go $GO_VERSION_MIN or newer is required."
            echo "  - Attempting to upgrade via package manager..."
            go_missing=true
        fi
    fi

    if [ "$go_missing" = true ]; then
        install_packages "golang" "go" "golang" "go" || exit 1
        
        if ! command -v go >/dev/null 2>&1; then
            print_error "Failed to install Go via package manager."
            exit 1
        fi
        
        local new_go_version
        new_go_version="$(go version | awk '{print $3}' | sed 's/^go//')"
        if ! version_ge "$new_go_version" "$GO_VERSION_MIN"; then
            print_error "Package manager provided Go $new_go_version, but $GO_VERSION_MIN or newer is required."
            exit 1
        fi
        go_version="$new_go_version"
    fi

    echo "  - Found Go $go_version"
}

build_go_sidecar() {
    print_step "3/6" "Building Go sidecar..."

    cd backend

    if [ ! -f "go.mod" ]; then
        print_error "go.mod not found in backend!"
        exit 1
    fi
    if [ ! -f "main.go" ]; then
        print_error "main.go not found in backend!"
        exit 1
    fi

    echo "  - Downloading Go modules..."
    go mod download

    echo "  - Compiling optimized binary..."
    go build -ldflags="-s -w" -o "../$SIDECAR_NAME" .

    cd ..

    if [ ! -f "$SIDECAR_NAME" ]; then
        print_error "Failed to build uploader binary!"
        exit 1
    fi

    chmod +x "$SIDECAR_NAME"
    echo "  - Go sidecar built successfully"
}

setup_python_env() {
    print_step "4/6" "Setting up Python environment..."

    if [ ! -f "frontend/requirements.txt" ]; then
        print_error "frontend/requirements.txt not found!"
        exit 1
    fi

    if [ -d "$VENV_DIR" ] && [ ! -x "$VENV_PYTHON" ]; then
        echo "  - Existing venv is incomplete; recreating..."
        rm -rf "$VENV_DIR"
    fi

    if [ -x "$VENV_PYTHON" ] && ! python_is_compatible "$VENV_PYTHON"; then
        echo "  - Existing venv uses an incompatible Python; recreating..."
        rm -rf "$VENV_DIR"
    fi

    if [ ! -x "$VENV_PYTHON" ]; then
        echo "  - Creating virtual environment..."
        "$PYTHON_CMD" -m venv "$VENV_DIR"
    else
        echo "  - Using existing compatible virtual environment..."
    fi

    echo "  - Installing Python dependencies..."
    "$VENV_PYTHON" -m pip install --upgrade pip
    "$VENV_PYTHON" -m pip install -r frontend/requirements.txt

    echo "  - Python environment ready"
}

build_executable() {
    print_step "5/6" "Building final executable..."

    if [ ! -f "$SIDECAR_NAME" ]; then
        print_error "$SIDECAR_NAME binary not found! Build Go sidecar first."
        exit 1
    fi

    echo "  - Packaging with PyInstaller..."
    cd frontend
    "$VENV_PYTHON" -m PyInstaller --noconsole --onefile --clean \
        --name "$APP_NAME" \
        --icon "../packaging/logo.ico" \
        --add-data "../$SIDECAR_NAME$ADD_DATA_SEP." \
        --add-data "../packaging/logo.ico$ADD_DATA_SEP." \
        --additional-hooks-dir "../packaging/pyinstaller_hooks" \
        --distpath "../dist" \
        --workpath "../build" \
        --specpath "../packaging" \
        --collect-all tkinterdnd2 \
        --exclude-module modules.ui_qt --exclude-module PySide6 --exclude-module shiboken6 \
        --collect-submodules modules.plugins \
        --hidden-import modules.plugins.imx \
        --hidden-import modules.plugins.pixhost \
        --hidden-import modules.plugins.vipr \
        --hidden-import modules.plugins.turbo \
        --hidden-import modules.plugins.imagebam \
        --hidden-import modules.plugins.imgur \
        main.py
    cd ..

    if [ ! -f "$DIST_EXE" ]; then
        print_error "Build failed! No executable found in dist/ folder."
        exit 1
    fi

    chmod +x "$DIST_EXE"
    echo "  - Executable built successfully"
}

verify_build() {
    print_step "6/6" "Verifying build..."

    local archive_list
    archive_list="$(mktemp)"
    trap "rm -f '$archive_list'" EXIT

    if [ ! -x "$PYI_ARCHIVE_VIEWER" ]; then
        print_error "pyi-archive_viewer not found in virtual environment."
        rm -f "$archive_list"
        exit 1
    fi

    echo "l" | "$PYI_ARCHIVE_VIEWER" "$DIST_EXE" >"$archive_list" 2>/dev/null

    if ! grep -Fq "$SIDECAR_NAME" "$archive_list"; then
        print_error "uploader sidecar was not bundled into $APP_NAME."
        rm -f "$archive_list"
        exit 1
    fi
    echo "  - Go sidecar bundled"

    if ! grep -Fq "tkinterdnd2" "$archive_list"; then
        print_error "tkinterdnd2 assets were not bundled."
        rm -f "$archive_list"
        exit 1
    fi
    echo "  - tkinterdnd2 assets bundled"

    rm -f "$archive_list"

    local size
    size="$(du -h "$DIST_EXE" | cut -f1)"
    echo "  - Final size: $size"
}

show_success() {
    echo
    echo -e "${GREEN}========================================================${NC}"
    echo -e "${GREEN}                  BUILD SUCCESS!${NC}"
    echo -e "${GREEN}========================================================${NC}"
    echo
    echo "Executable: $DIST_EXE"
    echo "Version: $VERSION"
    echo
}

clean_build() {
    echo "Cleaning build artifacts..."
    local clean_python="$PYTHON_CMD"
    if [ -z "$clean_python" ]; then
        if command -v python3 >/dev/null 2>&1; then
            clean_python="python3"
        elif command -v python >/dev/null 2>&1; then
            clean_python="python"
        fi
    fi
    if [ -n "$clean_python" ]; then
        "$clean_python" scripts/maintenance/clean_generated.py
    else
        rm -rf build dist htmlcov __pycache__ .pytest_cache frontend/__pycache__ frontend/.pytest_cache frontend/htmlcov backend/__debug_bin
        rm -f "packaging/$APP_NAME.spec" uploader uploader.exe .coverage .coverage.* logs/crash_log*.log crash_log*.log
    fi
    echo "Clean complete!"
}

main() {
    print_header

    case "${1:-}" in
        clean)
            clean_build
            exit 0
            ;;
        --clean)
            clean_build
            ;;
        --ci)
            ;;
        help|--help|-h)
            show_help
            exit 0
            ;;
        "")
            ;;
        *)
            print_error "Unknown option: $1"
            echo
            show_help
            exit 1
            ;;
    esac

    check_python
    check_go
    build_go_sidecar
    setup_python_env
    build_executable
    verify_build
    show_success
}

main "$@"
