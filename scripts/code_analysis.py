#!/usr/bin/env python3
"""
Python code analysis and formatting script
This script analyzes Python code using various tools and generates a comprehensive report.
"""

import os
import subprocess
import language_tool_python
import json
import concurrent.futures
from pathlib import Path

# Initialize language tool
tool = language_tool_python.LanguageTool('en-US')

def run_pylint(file_path):
    """Run pylint on a file and return issues."""
    try:
        result = subprocess.run(
            ['pylint', '--output-format=json', str(file_path)], 
            capture_output=True, 
            text=True, 
            timeout=60  # 60 second timeout
        )
        if result.returncode != 0:
            # Parse pylint JSON output
            issues = []
            if result.stdout:
                try:
                    pylint_output = json.loads(result.stdout)
                    for item in pylint_output:
                        issues.append({
                            'type': item.get('type', ''),
                            'message': item.get('message', ''),
                            'line': item.get('line', 0),
                            'column': item.get('column', 0)
                        })
                except json.JSONDecodeError:
                    # Fall back to text parsing if JSON parsing fails
                    issues = [{'type': 'pylint', 'message': line} for line in result.stdout.splitlines() if line.strip()]
            return {'pylint': issues}
        return {}
    except subprocess.TimeoutExpired:
        return {'pylint': [{'type': 'error', 'message': 'Timeout'}]}
    except Exception as e:
        return {'pylint': [{'type': 'error', 'message': str(e)}]}

def run_pyflakes(file_path):
    """Run pyflakes on a file and return issues."""
    try:
        result = subprocess.run(
            ['pyflakes', str(file_path)], 
            capture_output=True, 
            text=True, 
            timeout=30  # 30 second timeout
        )
        if result.returncode != 0 and result.stdout.strip():
            issues = [{'type': 'pyflakes', 'message': line} for line in result.stdout.splitlines() if line.strip()]
            return {'pyflakes': issues}
        return {}
    except subprocess.TimeoutExpired:
        return {'pyflakes': [{'type': 'error', 'message': 'Timeout'}]}
    except Exception as e:
        return {'pyflakes': [{'type': 'error', 'message': str(e)}]}

def run_pyright(file_path):
    """Run pyright on a file and return issues."""
    try:
        result = subprocess.run(
            ['pyright', '--outputjson', str(file_path)], 
            capture_output=True, 
            text=True, 
            timeout=60  # 60 second timeout
        )
        if result.returncode != 0:
            issues = []
            if result.stdout:
                try:
                    pyright_output = json.loads(result.stdout)
                    if 'diagnostics' in pyright_output:
                        for diagnostic in pyright_output['diagnostics']:
                            issues.append({
                                'type': 'pyright',
                                'message': diagnostic.get('message', ''),
                                'line': diagnostic.get('range', {}).get('start', {}).get('line', 0),
                                'severity': diagnostic.get('severity', '')
                            })
                except json.JSONDecodeError:
                    issues = [{'type': 'pyright', 'message': line} for line in result.stdout.splitlines() if line.strip()]
            return {'pyright': issues}
        return {}
    except subprocess.TimeoutExpired:
        return {'pyright': [{'type': 'error', 'message': 'Timeout'}]}
    except Exception as e:
        return {'pyright': [{'type': 'error', 'message': str(e)}]}

def check_async_await(file_path):
    """Check for async/await issues in Python files."""
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            content = file.read()
            
        issues = []
        
        # Check for async functions without await
        async_def_lines = [line for line in content.split('\n') if 'async def' in line]
        for line in async_def_lines:
            if 'await' not in line:
                issues.append({
                    'type': 'async_await',
                    'message': f"Async function '{line.strip()}' missing await usage"
                })
        
        # Check for await outside async functions  
        await_lines = [line for line in content.split('\n') if 'await' in line and 'async def' not in line]
        for line in await_lines:
            if 'async def' not in content or not any('async def' in l and 'await' in l for l in content.split('\n')):
                issues.append({
                    'type': 'async_await', 
                    'message': f"Await used outside async function: '{line.strip()}'"
                })
                
        return {'async_await': issues} if issues else {}
    except Exception as e:
        return {'async_await': [{'type': 'error', 'message': str(e)}]}

def check_grammar(file_path):
    """Check grammar in docstrings and comments."""
    try:
        with open(file_path, 'r', encoding='utf-8') as file:
            content = file.read()
            
        grammar_issues = []
        matches = tool.check(content)
        for match in matches:
            grammar_issues.append({
                'type': 'grammar',
                'message': match.message,
                'offset': match.offset,
                'error': match.context,
                'suggestions': match.replacements
            })
            
        return {'grammar': grammar_issues} if grammar_issues else {}
    except Exception as e:
        return {'grammar': [{'type': 'error', 'message': str(e)}]}

def format_code(file_path):
    """Format code with black."""
    try:
        result = subprocess.run(
            ['black', '--diff', str(file_path)], 
            capture_output=True, 
            text=True, 
            timeout=30  # 30 second timeout
        )
        if result.returncode == 0 and result.stdout.strip():
            return {'black': [{'type': 'formatting', 'message': 'Would reformat'}]}
        elif result.returncode == 1 and result.stdout.strip():
            return {'black': [{'type': 'formatting', 'message': 'Would reformat'}]}
        elif result.returncode == 0:
            return {}  # No changes needed
        else:
            return {'black': [{'type': 'error', 'message': result.stderr.strip() if result.stderr else 'Unknown error'}]}
    except subprocess.TimeoutExpired:
        return {'black': [{'type': 'error', 'message': 'Timeout'}]}
    except Exception as e:
        return {'black': [{'type': 'error', 'message': str(e)}]}

def sort_imports(file_path):
    """Sort imports with isort."""
    try:
        result = subprocess.run(
            ['isort', '--check-only', '--diff', str(file_path)], 
            capture_output=True, 
            text=True, 
            timeout=30  # 30 second timeout
        )
        if result.returncode != 0 and result.stdout.strip():
            issues = []
            for line in result.stdout.splitlines():
                if line.startswith('+') or line.startswith('-'):
                    issues.append({'type': 'imports', 'message': line})
            return {'isort': issues}
        return {}
    except subprocess.TimeoutExpired:
        return {'isort': [{'type': 'error', 'message': 'Timeout'}]}
    except Exception as e:
        return {'isort': [{'type': 'error', 'message': str(e)}]}

def analyze_file(file_path):
    """Analyze a single Python file."""
    issues = {}
    
    # Run all analysis tools
    issues.update(check_grammar(file_path))
    issues.update(run_pylint(file_path))
    issues.update(run_pyflakes(file_path))
    issues.update(run_pyright(file_path))
    issues.update(check_async_await(file_path))
    
    # Format and sort
    issues.update(format_code(file_path))
    issues.update(sort_imports(file_path))
    
    return {str(file_path): issues}

def main():
    """Main function to analyze all Python files in the directory."""
    report = {}
    
    # Define the directory to scan
    scan_dir = Path('D:/Breakdown')
    
    # Find all Python files (limit to a small subset for demonstration)
    python_files = list(scan_dir.rglob('*.py'))[:30]  # Limit to first 30 files for testing
    
    print(f"Found {len(python_files)} Python files to analyze")
    
    # Process files sequentially first to verify it works
    total_processed = 0
    
    for file_path in python_files:
        print(f"Analyzing {file_path}")
        try:
            issues = analyze_file(file_path)
            report.update(issues)
            total_processed += 1
            if total_processed % 5 == 0:
                print(f"Processed {total_processed}/{len(python_files)} files")
        except Exception as e:
            print(f"Error processing {file_path}: {str(e)}")
            report[str(file_path)] = {'error': str(e)}
    
    # Write report to file
    with open('code_analysis_report.json', 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    print(f"\nAnalysis complete. Report saved to code_analysis_report.json")
    print(f"Total files analyzed: {total_processed}")
    print("Sample report entries:")
    for i, (file_path, issues) in enumerate(list(report.items())[:3]):
        print(f"  {file_path}: {len(issues)} issue types")

if __name__ == "__main__":
    main()