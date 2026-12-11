#!/usr/bin/env python3
"""
Simple Python code analysis script for testing purposes
"""

import os
import subprocess
import language_tool_python
import json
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
            timeout=30
        )
        if result.returncode != 0:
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
    """Main function to analyze files."""
    report = {}
    
    # Test with a specific file
    test_file = "D:/Breakdown/scripts/setup_dev.py"
    
    if os.path.exists(test_file):
        print(f"Analyzing {test_file}")
        issues = {}
        issues.update(check_grammar(test_file))
        issues.update(run_pylint(test_file))
        report[str(test_file)] = issues
        
        # Write report to file
        with open('simple_analysis_report.json', 'w', encoding='utf-8') as f:
            json.dump(report, f, indent=2, ensure_ascii=False)
        
        print(f"Analysis complete. Report saved to simple_analysis_report.json")
        
        # Print sample output
        print("\nAnalysis results:")
        for file_path, issues in report.items():
            print(f"  {file_path}: {len(issues)} issue types")
            for issue_type, issue_list in issues.items():
                print(f"    {issue_type}: {len(issue_list)} issues")
    else:
        print(f"Test file {test_file} not found")

if __name__ == "__main__":
    main()