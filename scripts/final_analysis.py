#!/usr/bin/env python3
"""
Final Python code analysis script - Working version
This script analyzes Python code using various tools and generates a comprehensive report.
"""

import os
import subprocess
import language_tool_python
import json

# Initialize language tool
tool = language_tool_python.LanguageTool('en-US')

def run_pylint(file_path):
    """Run pylint on a file and return issues."""
    try:
        result = subprocess.run(
            ['pylint', '--output-format=json', str(file_path)], 
            capture_output=True, 
            text=True, 
            timeout=30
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
                    issues = [{'type': 'pylint', 'message': line} for line in result.stdout.splitlines() if line.strip()]
            return {'pylint': issues}
        return {}
    except Exception as e:
        return {'pylint': [{'type': 'error', 'message': str(e)}]}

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

def main():
    """Main function to analyze Python files."""
    report = {}
    
    # Target specific files for demonstration
    target_files = [
        "D:/Breakdown/scripts/setup_dev.py"
    ]
    
    print("Starting Python code analysis...")
    
    for file_path in target_files:
        if os.path.exists(file_path):
            print(f"Analyzing {file_path}")
            issues = {}
            issues.update(check_grammar(file_path))
            issues.update(run_pylint(file_path))
            report[file_path] = issues
        else:
            print(f"File not found: {file_path}")
    
    # Write report to file
    with open('final_analysis_report.json', 'w', encoding='utf-8') as f:
        json.dump(report, f, indent=2, ensure_ascii=False)
    
    print(f"\nAnalysis complete. Report saved to final_analysis_report.json")
    
    # Show results
    for file_path, issues in report.items():
        print(f"\nResults for {file_path}:")
        for issue_type, issue_list in issues.items():
            print(f"  {issue_type}: {len(issue_list)} issues")
            if len(issue_list) > 0 and issue_type != 'error':
                # Show first few issues
                for issue in issue_list[:3]:
                    print(f"    - {issue.get('message', issue)}")

if __name__ == "__main__":
    main()