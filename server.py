#!/usr/bin/env python3
"""
Modern File Server with macOS-like UI
A simple HTTP file server with drag-and-drop upload functionality.
"""

import argparse
import os
from pathlib import Path
from datetime import datetime

from flask import Flask, render_template, send_file, request, jsonify, abort
from werkzeug.utils import secure_filename

# Will be set from command line args
SERVE_DIRECTORY = None
MAX_CONTENT_LENGTH = 16 * 1024 * 1024 * 1024  # 16GB max file size

# Get the directory where this script is located for templates
# Use Path.resolve() to get the absolute path even when run from a different directory
SCRIPT_DIR = Path(__file__).resolve().parent

app = Flask(__name__, template_folder=str(SCRIPT_DIR / 'templates'))


def get_file_icon(filename):
    """Determine icon type based on file extension."""
    ext = Path(filename).suffix.lower()
    
    image_exts = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.svg', '.webp', '.ico', '.tiff'}
    video_exts = {'.mp4', '.avi', '.mov', '.mkv', '.wmv', '.flv', '.webm', '.m4v'}
    audio_exts = {'.mp3', '.wav', '.flac', '.aac', '.ogg', '.wma', '.m4a'}
    document_exts = {'.pdf', '.doc', '.docx', '.xls', '.xlsx', '.ppt', '.pptx', '.txt', '.rtf', '.odt'}
    code_exts = {'.py', '.js', '.ts', '.jsx', '.tsx', '.html', '.css', '.json', '.xml', '.yaml', '.yml', 
                 '.sh', '.bash', '.c', '.cpp', '.h', '.java', '.go', '.rs', '.rb', '.php', '.sql', '.md'}
    archive_exts = {'.zip', '.rar', '.7z', '.tar', '.gz', '.bz2', '.xz', '.dmg', '.iso'}
    
    if ext in image_exts:
        return 'image'
    elif ext in video_exts:
        return 'video'
    elif ext in audio_exts:
        return 'audio'
    elif ext in document_exts:
        return 'document'
    elif ext in code_exts:
        return 'code'
    elif ext in archive_exts:
        return 'archive'
    return 'file'


def format_size(size_bytes):
    """Format file size in human-readable format."""
    for unit in ['B', 'KB', 'MB', 'GB', 'TB']:
        if size_bytes < 1024:
            return f"{size_bytes:.1f} {unit}" if unit != 'B' else f"{size_bytes} {unit}"
        size_bytes /= 1024
    return f"{size_bytes:.1f} PB"


def get_directory_contents(path):
    """Get contents of a directory with metadata."""
    items = []
    try:
        for entry in sorted(os.scandir(path), key=lambda e: (not e.is_dir(), e.name.lower())):
            try:
                stat = entry.stat()
                rel_path = os.path.relpath(entry.path, SERVE_DIRECTORY)
                
                if entry.is_dir():
                    # Count items in directory
                    try:
                        item_count = len(os.listdir(entry.path))
                    except PermissionError:
                        item_count = 0
                    
                    items.append({
                        'name': entry.name,
                        'is_dir': True,
                        'rel_path': rel_path,
                        'item_count': item_count,
                        'modified': datetime.fromtimestamp(stat.st_mtime),
                    })
                else:
                    items.append({
                        'name': entry.name,
                        'is_dir': False,
                        'rel_path': rel_path,
                        'size': format_size(stat.st_size),
                        'size_bytes': stat.st_size,
                        'icon': get_file_icon(entry.name),
                        'modified': datetime.fromtimestamp(stat.st_mtime),
                    })
            except (PermissionError, OSError):
                continue
    except PermissionError:
        pass
    
    return items


@app.route('/')
def index():
    """Serve the main file browser interface."""
    rel_path = request.args.get('path', '')
    
    # Sanitize and resolve the path
    if rel_path:
        full_path = os.path.normpath(os.path.join(SERVE_DIRECTORY, rel_path))
        # Security check: ensure path is within serve directory
        if not full_path.startswith(os.path.normpath(SERVE_DIRECTORY)):
            abort(403)
    else:
        full_path = SERVE_DIRECTORY
    
    if not os.path.isdir(full_path):
        abort(404)
    
    items = get_directory_contents(full_path)
    
    # Determine parent path
    if rel_path:
        parent_path = os.path.dirname(rel_path)
        if parent_path == rel_path:
            parent_path = ''
    else:
        parent_path = None
    
    # Current path display
    current_path = os.path.basename(SERVE_DIRECTORY) + ('/' + rel_path if rel_path else '')
    
    return render_template(
        'index.html',
        items=items,
        current_path=current_path,
        current_rel_path=rel_path,
        parent_path=parent_path,
    )


@app.route('/download')
def download():
    """Download a file."""
    rel_path = request.args.get('path', '')
    if not rel_path:
        abort(400)
    
    full_path = os.path.normpath(os.path.join(SERVE_DIRECTORY, rel_path))
    
    # Security check
    if not full_path.startswith(os.path.normpath(SERVE_DIRECTORY)):
        abort(403)
    
    if not os.path.isfile(full_path):
        abort(404)
    
    return send_file(full_path, as_attachment=True)


@app.route('/preview')
def preview():
    """Serve image files for preview."""
    rel_path = request.args.get('path', '')
    if not rel_path:
        abort(400)
    
    full_path = os.path.normpath(os.path.join(SERVE_DIRECTORY, rel_path))
    
    # Security check
    if not full_path.startswith(os.path.normpath(SERVE_DIRECTORY)):
        abort(403)
    
    if not os.path.isfile(full_path):
        abort(404)
    
    # Verify it's an image file
    ext = Path(full_path).suffix.lower()
    image_exts = {'.jpg', '.jpeg', '.png', '.gif', '.bmp', '.svg', '.webp', '.ico', '.tiff'}
    if ext not in image_exts:
        abort(400)
    
    return send_file(full_path)


@app.route('/upload', methods=['POST'])
def upload():
    """Handle file uploads."""
    if 'file' not in request.files:
        return jsonify({'error': 'No file provided'}), 400
    
    file = request.files['file']
    if file.filename == '':
        return jsonify({'error': 'No file selected'}), 400
    
    # Get target directory from form
    rel_path = request.form.get('path', '')
    
    if rel_path:
        target_dir = os.path.normpath(os.path.join(SERVE_DIRECTORY, rel_path))
        # Security check
        if not target_dir.startswith(os.path.normpath(SERVE_DIRECTORY)):
            return jsonify({'error': 'Invalid path'}), 403
    else:
        target_dir = SERVE_DIRECTORY
    
    if not os.path.isdir(target_dir):
        return jsonify({'error': 'Directory not found'}), 404
    
    # Secure the filename
    filename = secure_filename(file.filename)
    if not filename:
        return jsonify({'error': 'Invalid filename'}), 400
    
    # Save the file
    file_path = os.path.join(target_dir, filename)
    
    try:
        file.save(file_path)
        return jsonify({'success': True, 'filename': filename})
    except Exception as e:
        return jsonify({'error': str(e)}), 500


def main():
    global SERVE_DIRECTORY
    
    parser = argparse.ArgumentParser(
        description='Modern File Server with macOS-like UI',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog='''
Examples:
  python server.py                    # Serve current directory on port 8222
  python server.py -p 8080            # Serve on port 8080
  python server.py -d /path/to/dir    # Serve specific directory
  python server.py -d ~/Downloads -p 9000
        '''
    )
    parser.add_argument(
        '-p', '--port',
        type=int,
        default=8222,
        help='Port to bind to (default: 8222)'
    )
    parser.add_argument(
        '-d', '--directory',
        type=str,
        default='.',
        help='Directory to serve (default: current directory)'
    )
    
    args = parser.parse_args()
    
    # Resolve and validate directory
    SERVE_DIRECTORY = os.path.abspath(os.path.expanduser(args.directory))
    
    if not os.path.isdir(SERVE_DIRECTORY):
        print(f"Error: Directory '{SERVE_DIRECTORY}' does not exist")
        return 1
    
    app.config['MAX_CONTENT_LENGTH'] = MAX_CONTENT_LENGTH
    
    print(f"""
╔══════════════════════════════════════════════════════════════╗
║                    Modern File Server                        ║
╠══════════════════════════════════════════════════════════════╣
║  Serving: {SERVE_DIRECTORY:<50} ║
║  URL:     http://0.0.0.0:{args.port:<40} ║
╚══════════════════════════════════════════════════════════════╝
    """)
    
    app.run(host='0.0.0.0', port=args.port, debug=False, threaded=True)


if __name__ == '__main__':
    main()
